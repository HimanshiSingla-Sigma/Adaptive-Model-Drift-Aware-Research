"""Predictive Performance Monitoring and Degradation Tracking."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, Any, Optional
import numpy as np

from ..models.evaluation import evaluate_classification, evaluate_regression, EvaluationMetrics


@dataclass(frozen=True)
class PerformanceEvidence:
    labels_available: bool
    current_metrics: Optional[Dict[str, float]]
    baseline_metrics: Optional[Dict[str, float]]
    degradation: Optional[Dict[str, float]] # Positive indicates degradation
    primary_metric: str
    primary_degradation: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "labels_available": self.labels_available,
            "current_metrics": {k: round(v, 4) for k, v in self.current_metrics.items()} if self.current_metrics else None,
            "baseline_metrics": {k: round(v, 4) for k, v in self.baseline_metrics.items()} if self.baseline_metrics else None,
            "degradation": {k: round(v, 4) for k, v in self.degradation.items()} if self.degradation else None,
            "primary_metric": self.primary_metric,
            "primary_degradation": round(self.primary_degradation, 4),
        }


def calculate_performance_degradation(
    baseline_metrics: Dict[str, float],
    current_metrics: Dict[str, float],
    higher_is_better: bool = True,
    epsilon: float = 1e-7,
) -> Dict[str, float]:
    """Calculates ABSOLUTE performance degradation across shared evaluation metrics (decision U5).

    Higher-is-better: Delta = M_base - M_t.  Lower-is-better (loss): Delta = L_t - L_base.
    Positive = worse than baseline; negative = improvement. `epsilon` is kept for signature
    compatibility and is no longer used (no division by the baseline).
    """
    degradation: Dict[str, float] = {}

    lower_better_keys = {"mae", "rmse", "mse", "log_loss", "loss"}

    for metric_name, current_val in current_metrics.items():
        if metric_name in baseline_metrics:
            base_val = baseline_metrics[metric_name]
            is_lower_better = metric_name.lower() in lower_better_keys or not higher_is_better

            if is_lower_better:
                # Loss metric: Delta = L_t - L_base
                deg = current_val - base_val
            else:
                # Higher-is-better metric: Delta = M_base - M_t
                deg = base_val - current_val

            degradation[metric_name] = float(deg)

    return degradation


def calculate_window_performance(
    y_true: Optional[np.ndarray],
    y_pred: np.ndarray,
    y_proba: Optional[np.ndarray],
    baseline_metrics: Optional[Dict[str, float]],
    task_type: str = "binary_classification",
    primary_metric: str = "f1",
) -> PerformanceEvidence:
    """Evaluates predictive performance on current monitoring window if labels are present."""
    if y_true is None or len(y_true) == 0:
        return PerformanceEvidence(
            labels_available=False,
            current_metrics=None,
            baseline_metrics=baseline_metrics,
            degradation=None,
            primary_metric=primary_metric,
            primary_degradation=0.0,
        )

    if task_type in ("binary_classification", "multiclass_classification"):
        eval_metrics = evaluate_classification(y_true, y_pred, y_proba, primary_metric=primary_metric)
    else:
        eval_metrics = evaluate_regression(y_true, y_pred, primary_metric=primary_metric)

    current_metrics = eval_metrics.metrics
    degradation = {}
    primary_deg = 0.0

    if baseline_metrics:
        degradation = calculate_performance_degradation(baseline_metrics, current_metrics)
        primary_deg = degradation.get(primary_metric, 0.0)

    return PerformanceEvidence(
        labels_available=True,
        current_metrics=current_metrics,
        baseline_metrics=baseline_metrics,
        degradation=degradation,
        primary_metric=primary_metric,
        primary_degradation=primary_deg,
    )
