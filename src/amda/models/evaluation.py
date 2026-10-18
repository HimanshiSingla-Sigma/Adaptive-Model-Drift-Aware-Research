"""Comprehensive Supervised Model Evaluation."""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Dict, Any, Optional, Union
import numpy as np
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    roc_auc_score,
    confusion_matrix,
    log_loss,
    mean_absolute_error,
    mean_squared_error,
    r2_score,
)


@dataclass(frozen=True)
class EvaluationMetrics:
    task_type: str
    primary_metric: str
    primary_metric_value: float
    metrics: Dict[str, float]
    confusion_matrix: Optional[list] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_type": self.task_type,
            "primary_metric": self.primary_metric,
            "primary_metric_value": round(self.primary_metric_value, 4),
            "metrics": {k: round(v, 4) for k, v in self.metrics.items()},
            "confusion_matrix": self.confusion_matrix,
        }


def evaluate_classification(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_proba: Optional[np.ndarray] = None,
    primary_metric: str = "f1",
) -> EvaluationMetrics:
    """Evaluates classification performance with robust edge case handling."""
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)

    acc = float(accuracy_score(y_true, y_pred))
    prec = float(precision_score(y_true, y_pred, zero_division=0))
    rec = float(recall_score(y_true, y_pred, zero_division=0))
    f1_binary = float(f1_score(y_true, y_pred, zero_division=0))
    f1_macro = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    f1_weighted = float(f1_score(y_true, y_pred, average="weighted", zero_division=0))

    metrics = {
        "accuracy": acc,
        "precision": prec,
        "recall": rec,
        "f1": f1_binary,
        "macro_f1": f1_macro,
        "weighted_f1": f1_weighted,
    }

    # ROC-AUC if probability or decision values available
    if y_proba is not None:
        try:
            if y_proba.ndim == 2 and y_proba.shape[1] == 2:
                auc_val = float(roc_auc_score(y_true, y_proba[:, 1]))
            else:
                auc_val = float(roc_auc_score(y_true, y_proba))
            metrics["roc_auc"] = auc_val
        except Exception:
            metrics["roc_auc"] = 0.50

        try:
            metrics["log_loss"] = float(log_loss(y_true, y_proba))
        except Exception:
            pass

    # Confusion matrix
    try:
        cm = confusion_matrix(y_true, y_pred).tolist()
    except Exception:
        cm = None

    primary_val = metrics.get(primary_metric, f1_macro)

    return EvaluationMetrics(
        task_type="binary_classification" if len(np.unique(y_true)) <= 2 else "multiclass_classification",
        primary_metric=primary_metric,
        primary_metric_value=primary_val,
        metrics=metrics,
        confusion_matrix=cm,
    )


def evaluate_regression(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    primary_metric: str = "rmse",
) -> EvaluationMetrics:
    """Evaluates regression performance."""
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)

    mae = float(mean_absolute_error(y_true, y_pred))
    mse = float(mean_squared_error(y_true, y_pred))
    rmse = float(np.sqrt(mse))

    # Safe R^2 calculation
    try:
        r2 = float(r2_score(y_true, y_pred))
    except Exception:
        r2 = 0.0

    metrics = {
        "mae": mae,
        "mse": mse,
        "rmse": rmse,
        "r2": r2,
    }

    primary_val = metrics.get(primary_metric, rmse)

    return EvaluationMetrics(
        task_type="regression",
        primary_metric=primary_metric,
        primary_metric_value=primary_val,
        metrics=metrics,
        confusion_matrix=None,
    )
