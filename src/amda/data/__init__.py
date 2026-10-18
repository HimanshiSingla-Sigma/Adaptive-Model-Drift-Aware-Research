"""AMDA Data Ingestion, Profiling, Schema Validation, and Preprocessing."""

from .schema import ColumnSchema, DatasetSchema
from .ingestion import load_dataset, compute_content_hash
from .validation import validate_dataset_quality, QualityReport
from .profiling import profile_dataset, DatasetProfile
from .preprocessing import (
    LeakageSafePreprocessor,
    create_elec2_feature_pipeline,
    split_dataset,
)

__all__ = [
    "ColumnSchema",
    "DatasetSchema",
    "load_dataset",
    "compute_content_hash",
    "validate_dataset_quality",
    "QualityReport",
    "profile_dataset",
    "DatasetProfile",
    "LeakageSafePreprocessor",
    "create_elec2_feature_pipeline",
    "split_dataset",
]
