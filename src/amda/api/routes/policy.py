"""Deterministic Adaptation Policy API Endpoints."""

from __future__ import annotations
from fastapi import APIRouter, HTTPException
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field

from ...policy.engine import AMDAEngine
from ...policy.models import EvidenceObject
from ...persistence import repo

router = APIRouter(prefix="/policy", tags=["Adaptation Policy"])


class EvaluatePolicyRequest(BaseModel):
    policy_variant: str = "A0"
    data_quality_valid: bool = True
    sample_count: int = 100
    drift_severity: float = 0.0
    labels_available: bool = False
    performance_degradation: float = 0.0
    model_type: str = "RandomForestClassifier"
    supports_incremental_update: bool = False
    has_compatible_historical_concept: bool = False
    historical_concept_similarity: float = 0.0
    budget_allows_retraining: bool = True


@router.post("/evaluate")
def evaluate_policy(req: EvaluatePolicyRequest) -> Dict[str, Any]:
    """Evaluates authoritative deterministic AMDA policy (Algorithm 1) given evidence."""
    engine = AMDAEngine()
    evidence = EvidenceObject(
        data_quality_valid=req.data_quality_valid,
        sample_count=req.sample_count,
        drift_severity=req.drift_severity,
        labels_available=req.labels_available,
        performance_degradation=req.performance_degradation,
        model_type=req.model_type,
        supports_incremental_update=req.supports_incremental_update,
        has_compatible_historical_concept=req.has_compatible_historical_concept,
        historical_concept_similarity=req.historical_concept_similarity,
        budget_allows_retraining=req.budget_allows_retraining,
    )

    decision = engine.evaluate(evidence, policy_variant=req.policy_variant)
    res = decision.to_dict()

    # Store in persistence
    repo.store_policy_decision(
        window_id="api_request_window",
        policy_variant=req.policy_variant,
        selected_action=res["selected_action"],
        decision_reason=res["decision_reason"],
        utility_scores=res["utility_scores"],
        feasible_actions=res["feasible_actions"],
        evidence_snapshot=res["evidence_snapshot"],
    )

    return res


@router.get("/decisions")
def list_decisions() -> List[Dict[str, Any]]:
    """Retrieves decision audit history."""
    return repo.select("policy_decisions")
