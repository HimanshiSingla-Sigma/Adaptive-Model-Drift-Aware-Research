"""Error Slice Analysis and Residual Profiling under Drift."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, Any, List, Optional
import numpy as np


@dataclass
class ErrorAnalysisResult:
    total_samples: int
    total_errors: int
    error_rate: float
    confusion_breakdown: Dict[str, int]
    top_error_slices: List[Dict[str, Any]]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_samples": self.total_samples,
            "total_errors": self.total_errors,
            "error_rate": round(self.error_rate, 4),
            "confusion_breakdown": self.confusion_breakdown,
            "top_error_slices": self.top_error_slices,
        }


def compute_error_slices(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    X_features: np.ndarray,
    feature_names: Optional[List[str]] = None,
    num_bins: int = 4,
) -> ErrorAnalysisResult:
    """Analyzes error distribution across feature quartiles/slices to detect localized degradation."""
    total_samples = len(y_true)
    if total_samples == 0:
        return ErrorAnalysisResult(0, 0, 0.0, {}, [])

    errors = (y_true != y_pred).astype(int)
    total_errors = int(np.sum(errors))
    error_rate = float(total_errors / total_samples)

    # Confusion breakdown for binary
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    confusion = {"TP": tp, "TN": tn, "FP": fp, "FN": fn}

    num_features = X_features.shape[1]
    if feature_names is None or len(feature_names) != num_features:
        feature_names = [f"feature_{i}" for i in range(num_features)]

    slices: List[Dict[str, Any]] = []

    # Identify feature slices with disproportionately high error rates
    for j in range(num_features):
        feat_col = X_features[:, j]
        feat_name = feature_names[j]

        # Bin feature into quartiles
        try:
            percentiles = np.percentile(feat_col, np.linspace(0, 100, num_bins + 1))
            for b in range(num_bins):
                low, high = percentiles[b], percentiles[b + 1]
                mask = (feat_col >= low) & (feat_col <= high) if b == num_bins - 1 else (feat_col >= low) & (feat_col < high)
                slice_samples = int(np.sum(mask))
                if slice_samples >= 10:
                    slice_errors = int(np.sum(errors[mask]))
                    slice_error_rate = float(slice_errors / slice_samples)
                    # Disproportionate error if significantly higher than overall error rate
                    if slice_error_rate > error_rate:
                        slices.append({
                            "feature": feat_name,
                            "slice_range": [round(float(low), 4), round(float(high), 4)],
                            "slice_samples": slice_samples,
                            "slice_error_rate": round(slice_error_rate, 4),
                            "error_ratio_to_global": round(slice_error_rate / max(error_rate, 1e-6), 2),
                        })
        except Exception:
            continue

    # Rank slices by error ratio
    slices.sort(key=lambda s: s["error_ratio_to_global"], reverse=True)

    return ErrorAnalysisResult(
        total_samples=total_samples,
        total_errors=total_errors,
        error_rate=error_rate,
        confusion_breakdown=confusion,
        top_error_slices=slices[:5],
    )
