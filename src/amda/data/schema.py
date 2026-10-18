"""Dataset Schema Representations and Type Discovery."""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import List, Dict, Any, Optional
import pandas as pd
import numpy as np


@dataclass(frozen=True)
class ColumnSchema:
    name: str
    dtype: str
    is_numeric: bool
    is_categorical: bool
    is_datetime: bool
    null_count: int
    null_percentage: float
    distinct_count: int
    sample_values: List[Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DatasetSchema:
    row_count: int
    column_count: int
    target_column: Optional[str]
    task_type: str
    columns: List[ColumnSchema]
    feature_columns: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "row_count": self.row_count,
            "column_count": self.column_count,
            "target_column": self.target_column,
            "task_type": self.task_type,
            "columns": [c.to_dict() for c in self.columns],
            "feature_columns": self.feature_columns,
        }

    @classmethod
    def infer_from_dataframe(
        cls,
        df: pd.DataFrame,
        target_column: Optional[str] = None,
        task_type: str = "binary_classification",
    ) -> DatasetSchema:
        """Infers strongly-typed schema from a pandas DataFrame."""
        columns: List[ColumnSchema] = []
        feature_columns: List[str] = []
        total_rows = len(df)

        for col in df.columns:
            s = df[col]
            null_count = int(s.isnull().sum())
            null_pct = float(null_count / max(total_rows, 1))
            distinct_cnt = int(s.nunique(dropna=True))

            is_num = bool(pd.api.types.is_numeric_dtype(s))
            is_cat = bool(
                pd.api.types.is_string_dtype(s)
                or isinstance(s.dtype, pd.CategoricalDtype)
                or pd.api.types.is_object_dtype(s)
            )
            is_dt = bool(pd.api.types.is_datetime64_any_dtype(s))

            sample_vals = [x if not pd.isna(x) else None for x in s.dropna().head(3).tolist()]

            col_schema = ColumnSchema(
                name=str(col),
                dtype=str(s.dtype),
                is_numeric=is_num,
                is_categorical=is_cat,
                is_datetime=is_dt,
                null_count=null_count,
                null_percentage=round(null_pct, 4),
                distinct_count=distinct_cnt,
                sample_values=sample_vals,
            )
            columns.append(col_schema)

            if target_column is None or col != target_column:
                feature_columns.append(str(col))

        return cls(
            row_count=total_rows,
            column_count=len(df.columns),
            target_column=target_column,
            task_type=task_type,
            columns=columns,
            feature_columns=feature_columns,
        )
