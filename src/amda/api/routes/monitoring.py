"""Mathematical Monitoring and Drift Detection API Endpoints."""

from __future__ import annotations
from fastapi import APIRouter, HTTPException
from typing import Dict, Any, List, Optional
import numpy as np
from pydantic import BaseModel, Field

from ...monitoring.drift_metrics import calculate_feature_drift
from ...monitoring.severity import calculate_drift_severity
from ...monitoring.performance_metrics import calculate_performance_degradation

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
