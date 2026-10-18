"""Consolidated Explainable AI Evidence Package."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
import numpy as np

from .shap_explainer import compute_shap_explanations, ShapExplanationResult
from .permutation import compute_permutation_importance, PermutationImportanceResult
from .error_analysis import compute_error_slices, ErrorAnalysisResult


@dataclass
class XAIEvidencePackage:
    shap_results: Optional[ShapExplanationResult] = None
    permutation_results: Optional[PermutationImportanceResult] = None
    error_analysis: Optional[ErrorAnalysisResult] = None
    top_contributing_features: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "shap": self.shap_results.to_dict() if self.shap_results else None,
            "permutation_importance": self.permutation_results.to_dict() if self.permutation_results else None,
            "error_analysis": self.error_analysis.to_dict() if self.error_analysis else None,
            "top_contributing_features": self.top_contributing_features,
        }


def generate_xai_package(
    model: Any,
    X_val: np.ndarray,
    y_val: Optional[np.ndarray] = None,
    feature_names: Optional[List[str]] = None,
    compute_shap: bool = True,
    compute_perm: bool = True,
    compute_errors: bool = True,
) -> XAIEvidencePackage:
    """Generates a complete multi-perspective XAI evidence package."""
    num_features = X_val.shape[1]
    if feature_names is None or len(feature_names) != num_features:
        feature_names = [f"feature_{i}" for i in range(num_features)]

    shap_res = None
    if compute_shap:
        shap_res = compute_shap_explanations(model, X_val, feature_names=feature_names)

    perm_res = None
    if compute_perm and y_val is not None and len(y_val) > 0:
        try:
            perm_res = compute_permutation_importance(model, X_val, y_val, feature_names=feature_names)
        except Exception:
            perm_res = None

    err_res = None
    if compute_errors and y_val is not None and len(y_val) > 0:
        y_pred = model.predict(X_val)
        err_res = compute_error_slices(y_val, y_pred, X_val, feature_names=feature_names)

    # Determine top contributing features consensus
    top_features = []
    if shap_res and shap_res.top_features_by_shap:
        top_features = [f["feature"] for f in shap_res.top_features_by_shap[:5]]
    elif perm_res and perm_res.top_features:
        top_features = [f["feature"] for f in perm_res.top_features[:5]]

    return XAIEvidencePackage(
        shap_results=shap_res,
        permutation_results=perm_res,
        error_analysis=err_res,
        top_contributing_features=top_features,
    )
