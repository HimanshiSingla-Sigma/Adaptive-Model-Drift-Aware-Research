"""Typed Agent State for LangGraph Orchestration."""

from __future__ import annotations
from typing import TypedDict, Optional, List, Dict, Any


class AgentState(TypedDict, total=False):
    """Immutable, typed state threaded through the LangGraph workflow."""
    # Identification & Metadata
    run_id: str
    project_id: str
    model_name: str
    policy_variant: str

    # Input Data & Artifacts
    reference_data: Any # np.ndarray
    current_data: Any   # np.ndarray
    current_labels: Optional[Any] # Optional[np.ndarray]
    feature_names: List[str]
    target_name: str
    incumbent_model: Any
    baseline_metrics: Dict[str, float]

    # Stage 1: Data Quality
    data_quality_valid: bool
    data_quality_report: Dict[str, Any]
    sample_count: int

    # Stage 2: Mathematical Drift
    drift_metrics: Dict[str, Any]
    aggregate_severity: float
    severity_category: str
    top_drifting_features: List[Dict[str, Any]]

    # Stage 3: Predictive Performance
    labels_available: bool
    performance_metrics: Optional[Dict[str, float]]
    performance_degradation: float

    # Stage 4: Authoritative Policy Decision
    decision: Optional[Dict[str, Any]]
    selected_action: str
    feasible_actions: List[str]
    rejected_reasons: Dict[str, str]
    utility_scores: Dict[str, float]
    decision_reason: str

    # Stage 5: Action Execution & Candidate Validation
    execution_result: Optional[Dict[str, Any]]
    candidate_model: Optional[Any]
    candidate_metrics: Optional[Dict[str, float]]
    candidate_validation: Optional[Dict[str, Any]]
    candidate_accepted: bool

    # Stage 6: Explainable AI
    xai_evidence: Optional[Dict[str, Any]]

    # Stage 7: Groq Natural Language Interpretation
    explanation: Optional[Dict[str, Any]]

    # Stage 8: Audit Logging & Traceability
    audit_trace: List[Dict[str, Any]]
    completed: bool
    error: Optional[str]
