"""Mathematical Monitoring and Drift Detection API Endpoints."""

from __future__ import annotations
from fastapi import APIRouter, HTTPException, Depends
from typing import Dict, Any, List, Optional
import numpy as np
from pydantic import BaseModel, Field

from ...monitoring.drift_metrics import calculate_feature_drift
from ...monitoring.severity import calculate_drift_severity
from ...monitoring.performance_metrics import calculate_performance_degradation
from ..security import AuthUser, get_current_user, verify_project_ownership
from ...services.monitoring_service import monitoring_service
from ...persistence.repository import AMDARepository

router = APIRouter(prefix="/monitoring", tags=["Monitoring"])


class DriftCalculationRequest(BaseModel):
    reference_data: List[List[float]]
    current_data: List[List[float]]
    feature_names: Optional[List[str]] = None
    alpha_ks: float = 0.40
    beta_w1: float = 0.30
    gamma_js: float = 0.30
    theta_1: float = 0.05
    theta_2: float = 0.10


class DegradationCalculationRequest(BaseModel):
    baseline_metrics: Dict[str, float]
    current_metrics: Dict[str, float]
    higher_is_better: bool = True


@router.post("/drift")
def calculate_drift(req: DriftCalculationRequest) -> Dict[str, Any]:
    """Calculates multidimensional drift metrics (KS, Wasserstein-1, JS, PSI) and aggregate severity."""
    ref_arr = np.asarray(req.reference_data)
    cur_arr = np.asarray(req.current_data)

    if ref_arr.ndim != 2 or cur_arr.ndim != 2:
        raise HTTPException(status_code=400, detail="Reference and current data must be 2D arrays")

    if ref_arr.shape[1] != cur_arr.shape[1]:
        raise HTTPException(status_code=400, detail="Feature dimension mismatch between reference and current windows")

    num_features = ref_arr.shape[1]
    feat_names = req.feature_names or [f"feature_{i}" for i in range(num_features)]

    scores = []
    for i in range(num_features):
        score = calculate_feature_drift(
            ref_arr[:, i],
            cur_arr[:, i],
            feature_name=feat_names[i],
            alpha_ks=0.05,
            psi_threshold=0.10,
        )
        scores.append(score)

    severity = calculate_drift_severity(
        scores,
        alpha_ks=req.alpha_ks,
        beta_w1=req.beta_w1,
        gamma_js=req.gamma_js,
        theta_1=req.theta_1,
        theta_2=req.theta_2,
    )

    return {
        "aggregate_severity": severity.aggregate_severity,
        "severity_category": severity.severity_category,
        "top_drifting_features": severity.top_drifting_features,
        "feature_metrics": {s.feature_name: s.to_dict() for s in scores},
    }


@router.post("/degradation")
def calculate_degradation(req: DegradationCalculationRequest) -> Dict[str, Any]:
    """Calculates relative performance degradation between baseline and current metrics."""
    deg = calculate_performance_degradation(
        baseline_metrics=req.baseline_metrics,
        current_metrics=req.current_metrics,
        higher_is_better=req.higher_is_better,
    )
    return {"degradation": {k: round(v, 4) for k, v in deg.items()}}


# ==============================================================================
# STAGE 4.0: PROJECT-SCOPED DRIFT MONITORING FOUNDATION
# ==============================================================================

class EvaluateMonitoringRequest(BaseModel):
    project_id: str
    dataset_id: Optional[str] = None
    dataset_version_id: Optional[str] = None
    sample_id: Optional[str] = None
    alpha_ks: float = 0.40
    beta_w1: float = 0.30
    gamma_js: float = 0.30
    # None = null-calibrated thresholds for the batch size (protocol v1.1); explicit values override
    theta_1: Optional[float] = None
    theta_2: Optional[float] = None
    ks_significance: float = Field(0.05, gt=0.0, lt=1.0, description="KS test significance level (not the KS weight)")


@router.get("/projects/{project_id}/status")
def get_project_monitoring_status(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Inspects project to determine if champion model, preprocessor, and reference state exist."""
    return monitoring_service.check_project_monitoring_readiness(project_id, user)


@router.post("/evaluate")
def evaluate_monitoring_batch(
    req: EvaluateMonitoringRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Evaluates mathematical feature drift and model performance for an authorized project batch."""
    return monitoring_service.evaluate_project_monitoring(
        project_id=req.project_id,
        user=user,
        dataset_id=req.dataset_id,
        dataset_version_id=req.dataset_version_id,
        sample_id=req.sample_id,
        alpha_ks=req.alpha_ks,
        beta_w1=req.beta_w1,
        gamma_js=req.gamma_js,
        theta_1=req.theta_1,
        theta_2=req.theta_2,
        ks_significance=req.ks_significance,
    )


@router.get("/projects/{project_id}/runs")
def list_project_monitoring_runs(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Retrieves all persisted monitoring runs for an authorized project."""
    verify_project_ownership(project_id, user, required_role="viewer")
    repo = AMDARepository()
    return repo.get_monitoring_runs(project_id)


@router.get("/runs/{run_id}")
def get_monitoring_run_details(
    run_id: str,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Retrieves single monitoring run details verifying project tenant access."""
    repo = AMDARepository()
    run = repo.get_monitoring_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Monitoring run '{run_id}' not found.")
    verify_project_ownership(run["project_id"], user, required_role="viewer")
    return run

