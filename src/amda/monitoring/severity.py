"""Drift Severity Assessment after Shakhovska & Pukach (2025)."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
import numpy as np

from .drift_metrics import FeatureDriftScore


@dataclass(frozen=True)
class SeverityAssessment:
    aggregate_severity: float
    severity_category: str # 'low', 'moderate', 'high'
    feature_severities: Dict[str, float]
    top_drifting_features: List[Dict[str, Any]]
    weights_used: Dict[str, float]
    thresholds_used: Dict[str, float]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "aggregate_severity": round(self.aggregate_severity, 4),
            "severity_category": self.severity_category,
            "feature_severities": {k: round(v, 4) for k, v in self.feature_severities.items()},
            "top_drifting_features": self.top_drifting_features,
            "weights_used": self.weights_used,
            "thresholds_used": self.thresholds_used,
        }


def calculate_drift_severity(
    feature_drift_scores: List[FeatureDriftScore],
    alpha_ks: float = 0.40,
    beta_w1: float = 0.30,
    gamma_js: float = 0.30,
    theta_1: float = 0.05,
    theta_2: float = 0.10,
    feature_importance_weights: Optional[Dict[str, float]] = None,
) -> SeverityAssessment:
    """Aggregates feature drift scores into multi-metric drift severity."""
    if not feature_drift_scores:
        return SeverityAssessment(
            aggregate_severity=0.0,
            severity_category="low",
            feature_severities={},
            top_drifting_features=[],
            weights_used={"alpha": alpha_ks, "beta": beta_w1, "gamma": gamma_js},
            thresholds_used={"theta_1": theta_1, "theta_2": theta_2},
        )

    feature_severities: Dict[str, float] = {}
    weighted_scores: List[float] = []
    feature_weights: List[float] = []

    for score in feature_drift_scores:
        # Per-feature multi-metric aggregation
        s_j = (
            alpha_ks * score.ks_statistic
            + beta_w1 * score.wasserstein_distance
            + gamma_js * score.jensen_shannon_divergence
        )
        feature_severities[score.feature_name] = float(s_j)

        w_j = 1.0
        if feature_importance_weights and score.feature_name in feature_importance_weights:
            w_j = max(0.0, float(feature_importance_weights[score.feature_name]))

        weighted_scores.append(s_j * w_j)
        feature_weights.append(w_j)

    total_weight = sum(feature_weights) if sum(feature_weights) > 0 else 1.0
    aggregate_severity = float(sum(weighted_scores) / total_weight)

    # Classify severity category
    if aggregate_severity < theta_1:
        category = "low"
    elif aggregate_severity < theta_2:
        category = "moderate"
    else:
        category = "high"

    # Rank top drifting features
    sorted_features = sorted(feature_severities.items(), key=lambda x: x[1], reverse=True)
    top_drifting = [
        {"feature": name, "severity": round(sev, 4)}
        for name, sev in sorted_features[:5]
    ]

    return SeverityAssessment(
        aggregate_severity=aggregate_severity,
        severity_category=category,
        feature_severities=feature_severities,
        top_drifting_features=top_drifting,
        weights_used={"alpha": alpha_ks, "beta": beta_w1, "gamma": gamma_js},
        thresholds_used={"theta_1": theta_1, "theta_2": theta_2},
    )
