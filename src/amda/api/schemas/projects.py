"""Project API Schemas."""

from __future__ import annotations
from typing import Optional, Dict, Any, List
from .base import AMDABaseModel, Field


class ProjectCreateRequest(AMDABaseModel):
    name: str
    description: Optional[str] = None
    settings: Dict[str, Any] = Field(default_factory=dict)


class ProjectResponse(AMDABaseModel):
    id: str
    owner_id: str
    name: str
    description: Optional[str] = None
    settings: Dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str
