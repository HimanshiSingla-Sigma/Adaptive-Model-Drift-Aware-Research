"""Research Experiments & Result Tables API Schemas."""

from __future__ import annotations
from typing import Optional, Dict, Any, List
from .base import AMDABaseModel, Field


class ResearchExperimentCreateRequest(AMDABaseModel):
    project_id: str
    name: str
    dataset_version_id: str
    experiment_family: str = "matrix_560" # 'reachability', 'ablation_study', 'matrix_560'
    protocol_version: str = "1.0.0"
    policy_variants: List[str] = Field(default_factory=lambda: ["A0", "A1", "A2", "A3", "A4", "A5", "A6", "B0", "B1", "B2"])
    scenarios: List[str] = Field(default_factory=lambda: ["SCENARIO_1_STABLE", "SCENARIO_2_COVARIATE_DRIFT", "SCENARIO_4_CONCEPT_DRIFT", "SCENARIO_5_RECURRING_DRIFT"])
    seeds: List[int] = Field(default_factory=lambda: [42, 123, 456, 789, 1024])


class ResearchExperimentResponse(AMDABaseModel):
    id: str
    project_id: str
    name: str
    protocol_version: str
    experiment_family: str
    planned_run_count: int
    status: str
    configuration: Dict[str, Any]
    created_at: str


class ResearchRunRecordResponse(AMDABaseModel):
    id: str
    research_experiment_id: str
    run_key: str
    policy_variant: str
    model_name: str
    dataset_name: str
    seed: int
    scenario_id: str
    status: str
    metrics: Dict[str, Any] = Field(default_factory=dict)
    error_summary: Optional[str] = None


class ResearchResultTableResponse(AMDABaseModel):
    id: str
    research_experiment_id: str
    table_name: str
    table_version: str
    table_type: str
    row_count: int
    column_schema: List[Dict[str, Any]]
    table_data: List[Dict[str, Any]]
    content_hash: str
    created_at: str


class TableExportRequest(AMDABaseModel):
    table_id: str
    format: str = "markdown" # 'csv', 'markdown', 'latex', 'json'
