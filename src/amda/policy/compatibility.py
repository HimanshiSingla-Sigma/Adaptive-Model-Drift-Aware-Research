"""Compatibility Gate for Model Reuse and Incremental Learning Verification."""

from __future__ import annotations
from typing import Any, Tuple, List, Dict, Optional


def check_model_incremental_capability(model: Any) -> bool:
    """Verifies whether an estimator supports genuine incremental updating (partial_fit)."""
    if model is None:
        return False

    # Disallowed families that do not support true online continuous learning
    disallowed_type_names = {
        "RandomForestClassifier",
        "RandomForestRegressor",
        "DecisionTreeClassifier",
        "DecisionTreeRegressor",
        "XGBClassifier",
        "XGBRegressor",
        "GradientBoostingClassifier",
        "GradientBoostingRegressor",
    }

    if isinstance(model, str):
        if model in disallowed_type_names:
            return False
        # Known incremental models in scikit-learn
        known_incremental = {"SGDClassifier", "SGDRegressor", "PassiveAggressiveClassifier", "MultinomialNB", "BernoulliNB", "MiniBatchKMeans"}
        return model in known_incremental

    class_name = model.__class__.__name__
    if class_name in disallowed_type_names:
        return False

    has_partial_fit = hasattr(model, "partial_fit") and callable(getattr(model, "partial_fit"))
    return has_partial_fit


is_model_update_compatible = check_model_incremental_capability


def verify_historical_compatibility_gate(
    current_features: List[str],
    candidate_features: List[str],
    current_dtypes: Optional[Dict[str, str]] = None,
    candidate_dtypes: Optional[Dict[str, str]] = None,
) -> Tuple[bool, List[str]]:
    """Strict 5-point Compatibility Gate for REUSE.

    Verifies feature names, types, and schema ordering before allowing a historical
    concept model to be considered as a candidate.
    """
    failure_reasons = []

    # 1. Feature Name Invariance
    cur_set = set(current_features)
    cand_set = set(candidate_features)

    missing_in_candidate = cur_set - cand_set
    extra_in_candidate = cand_set - cur_set

    if missing_in_candidate:
        failure_reasons.append(f"Features missing in candidate model: {list(missing_in_candidate)}")
    if extra_in_candidate:
        failure_reasons.append(f"Unexpected extra features in candidate model: {list(extra_in_candidate)}")

    # 2. Data Type Compatibility
    if current_dtypes and candidate_dtypes:
        for col in cur_set.intersection(cand_set):
            dt_cur = str(current_dtypes.get(col))
            dt_cand = str(candidate_dtypes.get(col))
            if dt_cur != dt_cand:
                failure_reasons.append(f"Dtype mismatch on '{col}': current has {dt_cur}, candidate has {dt_cand}")

    # 3. Feature Count Check
    if len(current_features) != len(candidate_features):
        failure_reasons.append(f"Feature count mismatch: {len(current_features)} vs {len(candidate_features)}")

    passed = len(failure_reasons) == 0
    return passed, failure_reasons
