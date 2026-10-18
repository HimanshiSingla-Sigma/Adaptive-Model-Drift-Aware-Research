"""AMDA Adaptation Policy Utility Formulations."""

from __future__ import annotations
from typing import Dict, Any, List
from .actions import AdaptationAction
from .models import EvidenceObject


def calculate_action_utilities(
    evidence: EvidenceObject,
    theta_1: float = 0.05,
    theta_2: float = 0.10,
    tau_perf: float = 0.10,
    c_retrain: float = 1.00,
    c_update: float = 0.30,
    c_reuse: float = 0.10,
    c_skip: float = 0.00,
    c_stale: float = 0.20,
    lambda_cost: float = 0.50,
    w_drift: float = 1.00,
    w_sim: float = 1.00,
) -> Dict[str, float]:
    """Calculates mathematical utility U(a | E_t) for all 4 adaptation actions.

    U(a | E_t) = Expected Gain - lambda * Cost
    Gains are normalized relative to operational significance thresholds.
    """
    utilities = {}

    # 1. RETRAIN utility
    # Gain scales with normalized drift intensity S / theta_2 or degradation Delta / tau_perf
    perf_factor = (evidence.performance_degradation / max(tau_perf, 1e-6)) if evidence.labels_available else 0.0
    drift_factor = evidence.drift_severity / max(theta_2, 1e-6)
    gain_retrain = w_drift * max(drift_factor, perf_factor)
    cost_retrain = lambda_cost * c_retrain
    utilities[str(AdaptationAction.RETRAIN)] = gain_retrain - cost_retrain

    # 2. UPDATE utility
    # Valid only if model supports incremental update
    if evidence.supports_incremental_update and evidence.sample_count >= evidence.min_update_threshold:
        # Update is optimal for moderate drift S / theta_1
        drift_mod_factor = evidence.drift_severity / max(theta_1, 1e-6)
        gain_update = w_drift * min(drift_mod_factor, 2.0)
        cost_update = lambda_cost * c_update
        utilities[str(AdaptationAction.UPDATE)] = gain_update - cost_update
    else:
        utilities[str(AdaptationAction.UPDATE)] = -999.0  # Infeasible

    # 3. REUSE utility
    # Valid if a compatible concept was matched
    if evidence.has_compatible_historical_concept:
        gain_reuse = w_sim * (evidence.historical_concept_similarity / 0.85)
        cost_reuse = lambda_cost * c_reuse
        utilities[str(AdaptationAction.REUSE)] = gain_reuse - cost_reuse
    else:
        utilities[str(AdaptationAction.REUSE)] = -999.0  # Infeasible

    # 4. SKIP utility
    # Retaining incumbent carries 0 cost, but incurs staleness penalty if model is stale
    staleness_cost = lambda_cost * (c_stale * evidence.staleness_score)
    utilities[str(AdaptationAction.SKIP)] = -staleness_cost

    return utilities
