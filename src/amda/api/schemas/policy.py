"""Policy API Schemas."""

from __future__ import annotations
from typing import Optional, Dict, Any, List
from .base import AMDABaseModel, Field


class PolicyVersionResponse(AMDABaseModel):
    id: str
    project_id: str
    name: str
    variant: str
    version: str
    configuration: Dict[str, Any]
    configuration_hash: str
    is_active: bool
    created_at: str


class PolicyEvaluationRequest(AMDABaseModel):
    project_id: str
    model_version_id: str
    monitoring_window_id: str
    policy_version_id: Optional[str] = None
    policy_variant: str = "A0"
