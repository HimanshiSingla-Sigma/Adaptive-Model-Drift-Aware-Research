"""Monitoring Data Windows Management."""

from __future__ import annotations
import hashlib
from dataclasses import dataclass
from typing import Optional, Dict, Any, List, Tuple
import pandas as pd
import numpy as np


@dataclass
class DataWindow:
    window_id: str
    window_type: str # 'reference', 'current', 'validation'
    features: pd.DataFrame
    labels: Optional[np.ndarray] = None
    sample_count: int = 0
    schema_hash: str = ""

    def __post_init__(self):
        if self.sample_count == 0 and self.features is not None:
            self.sample_count = len(self.features)
        if not self.schema_hash and self.features is not None:
            col_signature = "_".join(sorted([f"{c}:{self.features[c].dtype}" for c in self.features.columns]))
            self.schema_hash = hashlib.sha256(col_signature.encode()).hexdigest()[:16]


class WindowManager:
    """Manages reference baselines and streaming production monitoring windows."""

    def __init__(self):
        self._reference_window: Optional[DataWindow] = None
        self._windows: Dict[str, DataWindow] = {}

    def set_reference_window(
        self,
        features: pd.DataFrame,
        labels: Optional[np.ndarray] = None,
        window_id: str = "win_ref_0",
    ) -> DataWindow:
        """Sets the authoritative reference baseline window."""
        window = DataWindow(
            window_id=window_id,
            window_type="reference",
            features=features.copy(),
            labels=labels.copy() if labels is not None else None,
        )
        self._reference_window = window
        self._windows[window_id] = window
        return window

    def register_current_window(
        self,
        features: pd.DataFrame,
        labels: Optional[np.ndarray] = None,
        window_id: Optional[str] = None,
    ) -> DataWindow:
        """Registers a new current production monitoring window."""
        w_id = window_id or f"win_cur_{len(self._windows) + 1}"
        window = DataWindow(
            window_id=w_id,
            window_type="current",
            features=features.copy(),
            labels=labels.copy() if labels is not None else None,
        )
        self._windows[w_id] = window
        return window

    def get_reference_window(self) -> Optional[DataWindow]:
        return self._reference_window

    def get_window(self, window_id: str) -> Optional[DataWindow]:
        return self._windows.get(window_id)

    def check_schema_compatibility(self, window_a: DataWindow, window_b: DataWindow) -> Tuple[bool, List[str]]:
        """Verifies strict feature schema invariance between two windows."""
        mismatches = []
        cols_a = set(window_a.features.columns)
        cols_b = set(window_b.features.columns)

        missing_in_b = cols_a - cols_b
        extra_in_b = cols_b - cols_a

        if missing_in_b:
            mismatches.append(f"Features missing in current window: {list(missing_in_b)}")
        if extra_in_b:
            mismatches.append(f"Unexpected new features in current window: {list(extra_in_b)}")

        for col in cols_a.intersection(cols_b):
            dtype_a = str(window_a.features[col].dtype)
            dtype_b = str(window_b.features[col].dtype)
            if dtype_a != dtype_b:
                mismatches.append(f"Data type mismatch for '{col}': reference has {dtype_a}, current has {dtype_b}")

        is_compatible = len(mismatches) == 0
        return is_compatible, mismatches
