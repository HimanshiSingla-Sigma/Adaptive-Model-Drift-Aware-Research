"""Deterministic Adaptation Policy API Endpoints (what-if evaluation on the authoritative v1.1 engine)."""

from __future__ import annotations
from fastapi import APIRouter, HTTPException, Depends
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
import numpy as np

from ...policy.amda_policy import (
    DecisionState,
    HistoricalCandidate,
    SUPPORTED_VARIANTS,
    evaluate_variant,
    load_policy_config,
)
from ...monitoring.calibration import calibrated_severity_thresholds
from ...persistence import repo
from ..security import AuthUser, get_current_user, verify_project_ownership

router = APIRouter(prefix="/policy", tags=["Adaptation Policy"])


class EvaluatePolicyRequest(BaseModel):
    """Caller-supplied, hypothetical evidence. Results are labelled what-if and never drive execution."""
    policy_variant: str = "A0"
    data_quality_valid: bool = True
    sample_count: int = Field(100, ge=1)
    drift_severity: float = 0.0
    severity_category: Optional[str] = Field(None, pattern="^(low|moderate|high)$")
    labels_available: bool = False
    performance_degradation: float = 0.0
    # Optional one-sided 95% lower bound of the degradation; omitted = the hypothetical value is treated as exact
    performance_degradation_lower_bound: Optional[float] = None
    model_type: str = "RandomForestClassifier"
    # Measured macro-F1 gain of a compatible historical champion over the current one (REUSE what-if)
    historical_measured_gain: Optional[float] = None
    budget_allows_retraining: bool = True
    min_retrain_samples: Optional[int] = Field(None, ge=1)
    project_id: Optional[str] = None
    # Accepted for backward compatibility; not used by policy v1.1
    supports_incremental_update: bool = False
    has_compatible_historical_concept: bool = False
    historical_concept_similarity: float = 0.0


@router.post("/evaluate")
def evaluate_policy(
    req: EvaluatePolicyRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Runs the authoritative AMDA policy v1.1 (or an ablation/baseline) on what-if evidence.

    Authentication is required because the evaluation is persisted to policy_decisions.
    """
    if req.project_id:
        verify_project_ownership(req.project_id, user, required_role="viewer")
    if req.policy_variant.upper() not in SUPPORTED_VARIANTS:
        raise HTTPException(status_code=400, detail=f"Unsupported policy_variant. Supported: {list(SUPPORTED_VARIANTS)}")

    cfg = load_policy_config()
    thresholds = calibrated_severity_thresholds(req.sample_count, req.sample_count)
    category = req.severity_category or (
        "low" if req.drift_severity < thresholds["theta_1"]
        else "moderate" if req.drift_severity < thresholds["theta_2"] else "high"
    )
    historical = ()
    if req.historical_measured_gain is not None:
        historical = (HistoricalCandidate(
            model_version_id="what_if_historical_model",
            regime_distance=0.0, regime_threshold=1.0, schema_compatible=True, artifacts_loadable=True,
            measured_macro_f1=None, absolute_gain=req.historical_measured_gain,
            # What-if: the hypothetical gain is treated as exact (flagged confidence_assumed_certain)
            gain_quantiles=(float(req.historical_measured_gain),) * 101,
        ),)
    deg_quantiles = None
    if req.labels_available:
        d = req.performance_degradation
        lb = d if req.performance_degradation_lower_bound is None else min(req.performance_degradation_lower_bound, d)
        spread = d - lb
        # Monotone what-if distribution with 5th percentile = lb and median = d
        deg_quantiles = tuple(
            float(v) for v in np.interp(np.arange(101), [0, 5, 50, 95, 100], [lb - spread, lb, d, d + spread, d + 2 * spread])
        )
    state = DecisionState(
        drift_score=req.drift_severity,
        severity_category=category,
        sample_count=req.sample_count,
        max_missingness_delta=0.0 if req.data_quality_valid else 1.0,
        labels_available=req.labels_available,
        labelled_count=req.sample_count if req.labels_available else 0,
        labelled_class_count=2 if req.labels_available else 0,
        champion_degradation=req.performance_degradation if req.labels_available else None,
        champion_model_type=req.model_type,
        historical_candidates=historical,
        min_retrain_samples=req.min_retrain_samples,
        retrain_budget_available=req.budget_allows_retraining,
        degradation_quantiles=deg_quantiles,
    )
    outcome = evaluate_variant(state, req.policy_variant, cfg)
    res = outcome.to_dict()
    res["policy_variant"] = req.policy_variant.upper()
    res["evidence_snapshot"] = {
        **state.to_dict(),
        "severity_thresholds": thresholds,
        "what_if": True,
        "confidence_assumed_certain": (req.labels_available and req.performance_degradation_lower_bound is None)
        or req.historical_measured_gain is not None,
        "degradation_definition": "absolute (M_ref - M_t), macro-F1 points",
    }

    repo.store_policy_decision(
        window_id=None,  # what-if evaluations have no monitoring window (UUID FK)
        policy_variant=res["policy_variant"],
        selected_action=res["selected_action"],
        decision_reason=res["decision_reason"],
        utility_scores=res["utility_scores"],
        feasible_actions=res["feasible_actions"],
        evidence_snapshot=res["evidence_snapshot"],
        project_id=req.project_id,
        user_id=user.id,
    )
    return res


@router.get("/decisions")
def list_decisions(
    project_id: Optional[str] = None,
    user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Retrieves decision audit history scoped strictly to authenticated user's projects."""
    if project_id:
        verify_project_ownership(project_id, user, required_role="viewer")
        return repo.select("policy_decisions", filters={"project_id": str(project_id)})

    user_projects = repo.select("projects", filters={"owner_id": user.id})
    memberships = repo.select("project_members", filters={"user_id": user.id})
    user_project_ids = {str(p["id"]) for p in user_projects} | {str(m["project_id"]) for m in memberships}

    all_decisions = repo.select("policy_decisions")
    return [
        d for d in all_decisions
        if str(d.get("project_id")) in user_project_ids or str(d.get("user_id")) == str(user.id)
    ]
