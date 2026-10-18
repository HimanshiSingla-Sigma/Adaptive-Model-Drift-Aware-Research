"""Monitoring API Schemas."""

from __future__ import annotations
from typing import Optional, Dict, Any, List
from .base import AMDABaseModel, Field


class MonitoringWindowRegisterRequest(AMDABaseModel):
    project_id: str
    model_version_id: str
    dataset_version_id: str
    window_type: str = "current" # 'reference', 'current', 'validation'
    sample_count: int
    label_available: bool = False
    data_source_path: Optional[str] = None


class DriftEvaluationRequest(AMDABaseModel):
    reference_window_id: str
    current_window_id: str
    metrics: List[str] = Field(default_factory=lambda: ["ks", "wasserstein", "js", "psi"])
    feature_names: Optional[List[str]] = None


class DriftResultItem(AMDABaseModel):
    feature_name: Optional[str] = None
    metric_name: str
    metric_value: float
    threshold_value: Optional[float] = None
    p_value: Optional[float] = None
    is_drift_detected: bool = False


class MonitoringEvaluationResponse(AMDABaseModel):
    monitoring_window_id: str
    reference_window_id: str
    aggregate_severity: float
    severity_category: str # 'low', 'moderate', 'high', 'critical'
    is_drift_detected: bool
    feature_drift_results: List[DriftResultItem]
    performance_metrics: Optional[Dict[str, Any]] = None
    performance_degradation: Optional[Dict[str, Any]] = None
    labels_available: bool = False
    timestamp: str
