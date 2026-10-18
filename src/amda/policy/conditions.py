"""Necessary and Sufficient Conditions for Adaptation Policy Gates."""

from __future__ import annotations
from typing import List, Dict, Tuple
from .actions import AdaptationAction
from .models import EvidenceObject


def get_feasible_actions(evidence: EvidenceObject) -> Tuple[List[str], Dict[str, str]]:
    """Identifies feasible actions and documents rejection reasons for infeasible actions."""
    feasible: List[str] = [str(AdaptationAction.SKIP)] # SKIP is always structurally feasible
    rejected: Dict[str, str] = {}

    # Check RETRAIN feasibility
    if not evidence.budget_allows_retraining:
        rejected[str(AdaptationAction.RETRAIN)] = "Resource budget does not permit full retraining"
    elif evidence.sample_count < evidence.min_sample_threshold:
        rejected[str(AdaptationAction.RETRAIN)] = f"Sample count ({evidence.sample_count}) below minimum retraining threshold ({evidence.min_sample_threshold})"
    else:
        feasible.append(str(AdaptationAction.RETRAIN))

    # Check UPDATE feasibility
    if not evidence.supports_incremental_update:
        rejected[str(AdaptationAction.UPDATE)] = f"Active model ({evidence.model_type}) does not support incremental learning (partial_fit)"
    elif evidence.sample_count < evidence.min_update_threshold:
        rejected[str(AdaptationAction.UPDATE)] = f"Sample count ({evidence.sample_count}) below update threshold ({evidence.min_update_threshold})"
    elif not evidence.labels_available:
        rejected[str(AdaptationAction.UPDATE)] = "Ground truth labels are unavailable in current window; incremental update requires supervised labels"
    else:
        feasible.append(str(AdaptationAction.UPDATE))

    # Check REUSE feasibility
    if not evidence.has_compatible_historical_concept:
        rejected[str(AdaptationAction.REUSE)] = "No compatible historical model concept matched current distribution"
    else:
        feasible.append(str(AdaptationAction.REUSE))

    return feasible, rejected
