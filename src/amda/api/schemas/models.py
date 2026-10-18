"""Model API Schemas."""

from __future__ import annotations
from typing import Optional, Dict, Any, List
from .base import AMDABaseModel, Field


class ModelVersionResponse(AMDABaseModel):
    id: str
    project_id: str
    experiment_run_id: Optional[str] = None
    dataset_version_id: Optional[str] = None
    model_name: str
    version_number: int
    model_type: str
    task_type: str
    artifact_uri: str
    preprocessing_uri: str
    metrics: Dict[str, Any] = Field(default_factory=dict)
    feature_schema: Dict[str, Any] = Field(default_factory=dict)
    status: str
    parent_model_version_id: Optional[str] = None
    created_at: str


class ModelTrainRequest(AMDABaseModel):
    project_id: str
    dataset_version_id: str
    model_types: List[str] = Field(default_factory=lambda: ["RandomForestClassifier", "XGBClassifier", "SGDClassifier"])
    target_column: str
    hyperparameter_tuning: bool = True
    split_strategy: str = "stratified"
    seed: int = 42
