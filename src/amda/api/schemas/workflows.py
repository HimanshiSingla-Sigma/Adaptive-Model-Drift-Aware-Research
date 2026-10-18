"""LangGraph Workflow API Schemas."""

from __future__ import annotations
from typing import Optional, Dict, Any, List
from .base import AMDABaseModel, Field


class WorkflowStartRequest(AMDABaseModel):
    project_id: str
    dataset_version_id: str
    model_version_id: str
    monitoring_window_id: str
    policy_variant: str = "A0"
    enable_groq_explanation: bool = True


class WorkflowRunResponse(AMDABaseModel):
    id: str
    project_id: str
    decision_id: Optional[str] = None
    graph_version: str
    thread_id: str
    status: str
    started_at: str
    finished_at: Optional[str] = None
    final_state_summary: Dict[str, Any] = Field(default_factory=dict)
    error_summary: Optional[str] = None


class WorkflowNodeRunResponse(AMDABaseModel):
    id: str
    workflow_run_id: str
    node_name: str
    status: str
    started_at: str
    finished_at: Optional[str] = None
    input_summary: Dict[str, Any] = Field(default_factory=dict)
    output_summary: Dict[str, Any] = Field(default_factory=dict)
    error_summary: Optional[str] = None
