"""Adaptation Decision & Execution API Schemas."""

from __future__ import annotations
from typing import Optional, Dict, Any, List
from .base import AMDABaseModel, Field


class AdaptationDecisionResponse(AMDABaseModel):
    id: str
    project_id: str
    model_version_id: str
    monitoring_window_id: str
    policy_version_id: str
    selected_action: str # 'RETRAIN', 'UPDATE', 'REUSE', 'SKIP'
    policy_variant: str
    evidence_snapshot: Dict[str, Any]
    utility_calculations: Dict[str, Any] = Field(default_factory=dict)
    feasible_actions: List[str] = Field(default_factory=list)
    rejected_action_reasons: Dict[str, str] = Field(default_factory=dict)
    decision_status: str
    decision_reason: str
    created_at: str


class AdaptationExecuteRequest(AMDABaseModel):
    decision_id: str
    force_execution: bool = False
    idempotency_key: Optional[str] = None


class AdaptationExecutionResponse(AMDABaseModel):
    id: str
    decision_id: str
    action: str
    status: str # 'pending', 'running', 'completed', 'failed'
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    candidate_model_version_id: Optional[str] = None
    execution_metrics: Dict[str, Any] = Field(default_factory=dict)
    error_summary: Optional[str] = None


class CandidateValidationResponse(AMDABaseModel):
    id: str
    execution_id: str
    candidate_model_version_id: str
    baseline_model_version_id: str
    passed: bool
    acceptance_criteria: Dict[str, Any]
    validation_metrics: Dict[str, Any]
    rejection_reasons: List[str] = Field(default_factory=list)


class ApprovalResolveRequest(AMDABaseModel):
    approved: bool
    review_comment: Optional[str] = None
