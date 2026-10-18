"""Explainable AI (XAI) Suite for AMDA."""

from .shap_explainer import compute_shap_explanations, ShapExplanationResult
from .permutation import compute_permutation_importance, PermutationImportanceResult
from .error_analysis import compute_error_slices, ErrorAnalysisResult
from .summary import generate_xai_package, XAIEvidencePackage

__all__ = [
    "compute_shap_explanations",
    "ShapExplanationResult",
    "compute_permutation_importance",
    "PermutationImportanceResult",
    "compute_error_slices",
    "ErrorAnalysisResult",
    "generate_xai_package",
    "XAIEvidencePackage",
]
