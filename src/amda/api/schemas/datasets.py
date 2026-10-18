"""Dataset API Schemas."""

from __future__ import annotations
from typing import Optional, Dict, Any, List
from .base import AMDABaseModel, Field


class DatasetCreateRequest(AMDABaseModel):
    name: str
    description: Optional[str] = None
    source_type: str = "csv"


class DatasetResponse(AMDABaseModel):
    id: str
    project_id: str
    name: str
    description: Optional[str] = None
    source_type: str
    created_at: str


class DatasetVersionResponse(AMDABaseModel):
    id: str
    dataset_id: str
    version_number: int
    storage_path: str
    target_column: str
    task_type: str
    row_count: int
    column_count: int
    content_hash: str
    validation_status: str
    schema_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: str


class DataProfileResponse(AMDABaseModel):
    dataset_version_id: str
    row_count: int
    column_count: int
    columns: List[Dict[str, Any]]
    missing_value_counts: Dict[str, int]
    duplicate_row_count: int
    target_distribution: Dict[str, Any]
