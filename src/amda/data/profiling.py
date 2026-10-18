"""Statistical Data Profiling and Distribution Analysis."""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Dict, Any, List, Optional
import pandas as pd
import numpy as np


@dataclass
class ColumnProfile:
    name: str
    dtype: str
    count: int
    null_count: int
    distinct_count: int
    stats: Dict[str, Any]
    histogram: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DatasetProfile:
    row_count: int
    column_count: int
    columns: Dict[str, ColumnProfile]
    target_summary: Optional[Dict[str, Any]] = None
    correlations: Optional[Dict[str, Dict[str, float]]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "row_count": self.row_count,
            "column_count": self.column_count,
            "columns": {k: v.to_dict() for k, v in self.columns.items()},
            "target_summary": self.target_summary,
            "correlations": self.correlations,
        }


def profile_dataset(
    df: pd.DataFrame,
    target_column: Optional[str] = None,
    hist_bins: int = 10,
) -> DatasetProfile:
    """Computes comprehensive statistical profiles for all features."""
    col_profiles: Dict[str, ColumnProfile] = {}
    numeric_cols: List[str] = []

    for col in df.columns:
        s = df[col]
        dtype_str = str(s.dtype)
        cnt = int(s.count())
        null_cnt = int(s.isnull().sum())
        nunique = int(s.nunique(dropna=True))

        stats: Dict[str, Any] = {}
        hist_data: Optional[Dict[str, Any]] = None

        if pd.api.types.is_numeric_dtype(s):
            numeric_cols.append(col)
            clean_s = s.dropna()
            if len(clean_s) > 0:
                stats = {
                    "mean": round(float(clean_s.mean()), 4),
                    "std": round(float(clean_s.std(ddof=1)), 4) if len(clean_s) > 1 else 0.0,
                    "min": round(float(clean_s.min()), 4),
                    "q25": round(float(clean_s.quantile(0.25)), 4),
                    "median": round(float(clean_s.median()), 4),
                    "q75": round(float(clean_s.quantile(0.75)), 4),
                    "max": round(float(clean_s.max()), 4),
                }
                # Empirical histogram
                try:
                    counts, bin_edges = np.histogram(clean_s, bins=hist_bins)
                    hist_data = {
                        "bin_edges": [round(float(b), 4) for b in bin_edges],
                        "counts": [int(c) for c in counts],
                        "proportions": [round(float(c / len(clean_s)), 4) for c in counts],
                    }
                except Exception:
                    hist_data = None
        else:
            # Categorical statistics
            top_counts = s.value_counts(dropna=True).head(5).to_dict()
            stats = {
                "top_categories": {str(k): int(v) for k, v in top_counts.items()},
            }

        col_profiles[col] = ColumnProfile(
            name=col,
            dtype=dtype_str,
            count=cnt,
            null_count=null_cnt,
            distinct_count=nunique,
            stats=stats,
            histogram=hist_data,
        )

    # Target summary
    target_summary = None
    if target_column and target_column in df.columns:
        t_counts = df[target_column].value_counts(dropna=False).to_dict()
        target_summary = {
            "target_column": target_column,
            "class_counts": {str(k): int(v) for k, v in t_counts.items()},
            "class_proportions": {
                str(k): round(float(v / len(df)), 4) for k, v in t_counts.items()
            },
        }

    # Correlation matrix for continuous variables
    correlations = None
    if len(numeric_cols) > 1:
        corr_matrix = df[numeric_cols].corr().round(4).to_dict()
        correlations = {str(k): {str(sub_k): float(val) if not np.isnan(val) else 0.0 for sub_k, val in sub_v.items()} for k, sub_v in corr_matrix.items()}

    return DatasetProfile(
        row_count=len(df),
        column_count=len(df.columns),
        columns=col_profiles,
        target_summary=target_summary,
        correlations=correlations,
    )
