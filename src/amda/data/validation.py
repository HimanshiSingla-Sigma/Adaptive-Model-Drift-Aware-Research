"""Data Quality Validation and Pre-Flight Checks."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
import pandas as pd
import numpy as np


@dataclass
class QualityReport:
    is_valid: bool
    issues: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "is_valid": self.is_valid,
            "issues": self.issues,
            "warnings": self.warnings,
            "metrics": self.metrics,
        }


def validate_dataset_quality(
    df: pd.DataFrame,
    target_column: Optional[str] = None,
    max_missing_ratio: float = 0.50,
    max_duplicate_ratio: float = 0.20,
    min_rows: int = 50,
) -> QualityReport:
    """Performs rigorous pre-flight data quality validation."""
    issues: List[str] = []
    warnings: List[str] = []
    metrics: Dict[str, Any] = {}

    total_rows = len(df)
    total_cols = len(df.columns)
    metrics["total_rows"] = total_rows
    metrics["total_columns"] = total_cols

    # 1. Row count check
    if total_rows < min_rows:
        issues.append(f"Dataset has only {total_rows} rows, which is below the minimum requirement of {min_rows}.")

    # 2. Duplicate rows check
    dup_count = int(df.duplicated().sum())
    dup_ratio = dup_count / max(total_rows, 1)
    metrics["duplicate_rows"] = dup_count
    metrics["duplicate_ratio"] = round(dup_ratio, 4)
    if dup_ratio > max_duplicate_ratio:
        warnings.append(f"High duplicate row proportion: {dup_ratio:.2%} ({dup_count} duplicates).")

    # 3. Missing values check per column
    missing_by_col = {}
    for col in df.columns:
        null_count = int(df[col].isnull().sum())
        null_ratio = null_count / max(total_rows, 1)
        if null_ratio > 0:
            missing_by_col[col] = {"count": null_count, "ratio": round(null_ratio, 4)}
        if null_ratio > max_missing_ratio:
            issues.append(f"Column '{col}' has {null_ratio:.2%} missing values, exceeding limit {max_missing_ratio:.2%}.")
    metrics["columns_with_missing_values"] = missing_by_col

    # 4. Zero variance / constant columns
    constant_cols = []
    for col in df.columns:
        if df[col].nunique(dropna=True) <= 1:
            constant_cols.append(col)
    if constant_cols:
        warnings.append(f"Constant columns detected (zero variance): {constant_cols}")
    metrics["constant_columns"] = constant_cols

    # 5. Target column validation if specified
    if target_column:
        if target_column not in df.columns:
            issues.append(f"Specified target column '{target_column}' is missing from the dataset.")
        else:
            target_series = df[target_column]
            target_nulls = int(target_series.isnull().sum())
            if target_nulls > 0:
                issues.append(f"Target column '{target_column}' contains {target_nulls} null values.")

            target_nunique = int(target_series.nunique(dropna=True))
            metrics["target_classes_count"] = target_nunique
            if target_nunique < 2:
                issues.append(f"Target column '{target_column}' has only {target_nunique} distinct class. At least 2 are required.")

            class_dist = target_series.value_counts(dropna=False).to_dict()
            metrics["target_distribution"] = {str(k): int(v) for k, v in class_dist.items()}

    is_valid = len(issues) == 0
    return QualityReport(
        is_valid=is_valid,
        issues=issues,
        warnings=warnings,
        metrics=metrics,
    )
