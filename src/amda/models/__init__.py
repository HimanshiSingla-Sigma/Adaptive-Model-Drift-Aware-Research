"""AMDA Supervised Model Lifecycle, Training, Evaluation, and Registry."""

from .evaluation import evaluate_classification, evaluate_regression, EvaluationMetrics
from .training import train_baseline_models, tune_models, ModelTrainingResult
from .prediction import ModelPredictor
from .registry import ModelRegistry, RegisteredModel

__all__ = [
    "evaluate_classification",
    "evaluate_regression",
    "EvaluationMetrics",
    "train_baseline_models",
    "tune_models",
    "ModelTrainingResult",
    "ModelPredictor",
    "ModelRegistry",
    "RegisteredModel",
]
