"""Explainable AI: SHAP Explanations and Drift Attribution."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional, Tuple
import numpy as np
import pandas as pd
import shap


@dataclass
class ShapExplanationResult:
    feature_names: List[str]
    mean_abs_shap: Dict[str, float]
    top_features_by_shap: List[Dict[str, Any]]
    sample_shap_values: Optional[List[List[float]]] = None
    expected_value: Optional[float] = None
    explainer_type: str = "TreeExplainer"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "explainer_type": self.explainer_type,
            "mean_abs_shap": {k: round(v, 4) for k, v in self.mean_abs_shap.items()},
            "top_features_by_shap": self.top_features_by_shap,
            "expected_value": round(float(self.expected_value), 4) if self.expected_value is not None else None,
        }


def compute_shap_explanations(
    model: Any,
    X_sample: np.ndarray,
    feature_names: Optional[List[str]] = None,
    max_samples: int = 200,
    random_state: int = 42,
) -> ShapExplanationResult:
    """Computes SHAP feature attributions on a representative sample of data.

    Uses TreeExplainer for tree ensembles (RandomForest, DecisionTree, GradientBoosting)
    and falls back to LinearExplainer or PermutationExplainer for other model types.
    """
    if len(X_sample) > max_samples:
        rng = np.random.default_rng(random_state)
        indices = rng.choice(len(X_sample), size=max_samples, replace=False)
        X_eval = X_sample[indices]
    else:
        X_eval = X_sample

    num_features = X_eval.shape[1]
    if feature_names is None or len(feature_names) != num_features:
        feature_names = [f"feature_{i}" for i in range(num_features)]

    explainer_type = "TreeExplainer"
    try:
        # Determine appropriate SHAP explainer
        class_name = model.__class__.__name__
        if "Forest" in class_name or "Tree" in class_name or "Boosting" in class_name:
            explainer = shap.TreeExplainer(model)
            explainer_type = "TreeExplainer"
            shap_values = explainer.shap_values(X_eval)
        elif "Logistic" in class_name or "SGD" in class_name:
            explainer = shap.LinearExplainer(model, X_eval)
            explainer_type = "LinearExplainer"
            shap_values = explainer.shap_values(X_eval)
        else:
            explainer = shap.Explainer(model.predict, X_eval)
            explainer_type = "GenericExplainer"
            shap_values = explainer(X_eval).values

        # Format SHAP values: if list (classification), take positive class or mean across classes
        if isinstance(shap_values, list):
            # Binary or multiclass: take positive class (index 1) if binary
            if len(shap_values) == 2:
                raw_shap = np.asarray(shap_values[1])
            else:
                raw_shap = np.mean([np.abs(s) for s in shap_values], axis=0)
        elif hasattr(shap_values, "values"):
            raw_shap = np.asarray(shap_values.values)
        else:
            raw_shap = np.asarray(shap_values)

        # Handle 3D output [samples, features, classes]
        if raw_shap.ndim == 3:
            raw_shap = raw_shap[:, :, 1] if raw_shap.shape[2] == 2 else np.mean(np.abs(raw_shap), axis=2)

        # Compute mean absolute SHAP value per feature
        mean_abs = np.mean(np.abs(raw_shap), axis=0)
        mean_abs_dict = {
            feature_names[i]: float(mean_abs[i])
            for i in range(num_features)
        }

        # Rank top features
        ranked = sorted(mean_abs_dict.items(), key=lambda x: x[1], reverse=True)
        top_ranked = [
            {"feature": k, "mean_abs_shap": round(v, 4), "rank": i + 1}
            for i, (k, v) in enumerate(ranked[:10])
        ]

        expected_val = None
        if hasattr(explainer, "expected_value"):
            ev = explainer.expected_value
            if isinstance(ev, (list, np.ndarray)):
                expected_val = float(ev[1]) if len(ev) > 1 else float(ev[0])
            elif isinstance(ev, (int, float, np.floating)):
                expected_val = float(ev)

        return ShapExplanationResult(
            feature_names=feature_names,
            mean_abs_shap=mean_abs_dict,
            top_features_by_shap=top_ranked,
            expected_value=expected_val,
            explainer_type=explainer_type,
        )

    except Exception as exc:
        # Graceful fallback: model-native feature importance or coefficients
        fallback_weights = {}
        if hasattr(model, "feature_importances_"):
            fi = model.feature_importances_
            fallback_weights = {feature_names[i]: float(fi[i]) for i in range(num_features)}
        elif hasattr(model, "coef_"):
            coef = np.abs(model.coef_).flatten()
            fallback_weights = {feature_names[i]: float(coef[i]) for i in range(min(num_features, len(coef)))}
        else:
            fallback_weights = {feature_names[i]: 1.0 / num_features for i in range(num_features)}

        ranked = sorted(fallback_weights.items(), key=lambda x: x[1], reverse=True)
        top_ranked = [
            {"feature": k, "mean_abs_shap": round(v, 4), "rank": i + 1}
            for i, (k, v) in enumerate(ranked[:10])
        ]

        return ShapExplanationResult(
            feature_names=feature_names,
            mean_abs_shap=fallback_weights,
            top_features_by_shap=top_ranked,
            expected_value=0.5,
            explainer_type=f"FallbackFeatureImportance ({str(exc)[:40]})",
        )
