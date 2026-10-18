"""Model-agnostic permutation feature importance with confidence statistics."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, Any, List, Optional
import numpy as np
from sklearn.inspection import permutation_importance


@dataclass
class PermutationImportanceResult:
    feature_names: List[str]
    importances_mean: Dict[str, float]
    importances_std: Dict[str, float]
    top_features: List[Dict[str, Any]]
    scoring: str
    n_repeats: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "scoring": self.scoring,
            "n_repeats": self.n_repeats,
            "importances_mean": {k: round(v, 4) for k, v in self.importances_mean.items()},
            "importances_std": {k: round(v, 4) for k, v in self.importances_std.items()},
            "top_features": self.top_features,
        }


def compute_permutation_importance(
    model: Any,
    X_val: np.ndarray,
    y_val: np.ndarray,
    feature_names: Optional[List[str]] = None,
    scoring: str = "f1",
    n_repeats: int = 5,
    random_state: int = 42,
) -> PermutationImportanceResult:
    """Computes permutation importance on a validation partition with standard deviations."""
    num_features = X_val.shape[1]
    if feature_names is None or len(feature_names) != num_features:
        feature_names = [f"feature_{i}" for i in range(num_features)]

    # Compute permutation importance using scikit-learn
    perm_res = permutation_importance(
        model,
        X_val,
        y_val,
        scoring=scoring,
        n_repeats=n_repeats,
        random_state=random_state,
        n_jobs=-1,
    )

    importances_mean = {
        feature_names[i]: float(perm_res.importances_mean[i])
        for i in range(num_features)
    }
    importances_std = {
        feature_names[i]: float(perm_res.importances_std[i])
        for i in range(num_features)
    }

    # Rank top features
    ranked = sorted(importances_mean.items(), key=lambda x: x[1], reverse=True)
    top_features = [
        {
            "feature": k,
            "importance_mean": round(v, 4),
            "importance_std": round(importances_std[k], 4),
            "rank": i + 1,
        }
        for i, (k, v) in enumerate(ranked[:10])
    ]

    return PermutationImportanceResult(
        feature_names=feature_names,
        importances_mean=importances_mean,
        importances_std=importances_std,
        top_features=top_features,
        scoring=scoring,
        n_repeats=n_repeats,
    )
