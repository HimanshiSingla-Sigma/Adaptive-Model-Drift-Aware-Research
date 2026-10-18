"""Supervised Model Training, Candidate Generation, and Hyperparameter Tuning."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional, Tuple
import numpy as np
from sklearn.linear_model import LogisticRegression, SGDClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.model_selection import StratifiedKFold, GridSearchCV, RandomizedSearchCV

from .evaluation import evaluate_classification, EvaluationMetrics


@dataclass
class ModelTrainingResult:
    model_name: str
    model: Any
    stage: str # 'baseline' or 'tuned'
    best_params: Dict[str, Any] = field(default_factory=dict)
    cv_score: float = 0.0
    val_metrics: Optional[EvaluationMetrics] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model_name": self.model_name,
            "stage": self.stage,
            "best_params": self.best_params,
            "cv_score": round(self.cv_score, 4),
            "val_metrics": self.val_metrics.to_dict() if self.val_metrics else None,
        }


def get_default_model_pool(seed: int = 42) -> Dict[str, Any]:
    """Instantiates the standard AMDA supervised model pool."""
    return {
        "Logistic Regression": LogisticRegression(
            max_iter=1000,
            random_state=seed,
        ),
        "Decision Tree": DecisionTreeClassifier(
            max_depth=10,
            random_state=seed,
        ),
        "Random Forest": RandomForestClassifier(
            n_estimators=100,
            min_samples_leaf=2,
            random_state=seed,
            n_jobs=-1,
        ),
        "SGD Classifier": SGDClassifier(
            loss="log_loss",
            max_iter=1000,
            random_state=seed,
        ),
        "Gradient Boosting": GradientBoostingClassifier(
            n_estimators=100,
            max_depth=4,
            random_state=seed,
        ),
    }


def train_baseline_models(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    seed: int = 42,
    model_names: Optional[List[str]] = None,
) -> Dict[str, ModelTrainingResult]:
    """Trains baseline models on training set and evaluates them on validation set."""
    pool = get_default_model_pool(seed)
    results: Dict[str, ModelTrainingResult] = {}

    selected_names = model_names or list(pool.keys())

    for name in selected_names:
        if name not in pool:
            continue
        model = pool[name]
        model.fit(X_train, y_train)

        # Predict
        y_val_pred = model.predict(X_val)
        y_val_proba = None
        if hasattr(model, "predict_proba"):
            y_val_proba = model.predict_proba(X_val)
        elif hasattr(model, "decision_function"):
            y_val_proba = model.decision_function(X_val)

        val_metrics = evaluate_classification(y_val, y_val_pred, y_val_proba, primary_metric="f1")

        results[name] = ModelTrainingResult(
            model_name=name,
            model=model,
            stage="baseline",
            best_params=model.get_params(),
            cv_score=val_metrics.primary_metric_value,
            val_metrics=val_metrics,
        )

    return results


def tune_models(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    seed: int = 42,
    cv_splits: int = 3,
    model_names: Optional[List[str]] = None,
) -> Dict[str, ModelTrainingResult]:
    """Performs hyperparameter search with StratifiedKFold cross-validation."""
    cv = StratifiedKFold(n_splits=cv_splits, shuffle=True, random_state=seed)
    results: Dict[str, ModelTrainingResult] = {}

    grids = {
        "Logistic Regression": (
            LogisticRegression(max_iter=2000, random_state=seed),
            {"C": [0.01, 0.1, 1.0, 10.0], "solver": ["lbfgs"]},
        ),
        "Decision Tree": (
            DecisionTreeClassifier(random_state=seed),
            {"max_depth": [5, 8, 12, None], "min_samples_split": [2, 5]},
        ),
        "Random Forest": (
            RandomForestClassifier(random_state=seed, n_jobs=-1),
            {"n_estimators": [100, 200], "max_depth": [8, 16, None], "min_samples_leaf": [2, 4]},
        ),
        "SGD Classifier": (
            SGDClassifier(loss="log_loss", random_state=seed),
            {"alpha": [1e-4, 1e-3, 1e-2], "penalty": ["l2", "elasticnet"]},
        ),
    }

    target_names = model_names or list(grids.keys())

    for name in target_names:
        if name not in grids:
            continue
        base_estimator, param_grid = grids[name]
        search = GridSearchCV(
            estimator=base_estimator,
            param_grid=param_grid,
            cv=cv,
            scoring="f1_macro",
            n_jobs=-1,
        )
        search.fit(X_train, y_train)

        best_model = search.best_estimator_

        # Evaluate on validation
        y_val_pred = best_model.predict(X_val)
        y_val_proba = None
        if hasattr(best_model, "predict_proba"):
            y_val_proba = best_model.predict_proba(X_val)

        val_metrics = evaluate_classification(y_val, y_val_pred, y_val_proba, primary_metric="f1")

        results[name] = ModelTrainingResult(
            model_name=name,
            model=best_model,
            stage="tuned",
            best_params=search.best_params_,
            cv_score=float(search.best_score_),
            val_metrics=val_metrics,
        )

    return results
