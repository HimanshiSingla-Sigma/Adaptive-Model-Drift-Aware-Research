"""Candidate Model Holdout Validation and Promotion Verification."""

from __future__ import annotations
from typing import Dict, Any, Tuple, List, Optional
import numpy as np


def validate_candidate_model(
    candidate_metrics: Dict[str, float],
    baseline_metrics: Dict[str, float],
    primary_metric: str = "f1",
    min_gain_margin: float = 0.01,
    higher_is_better: bool = True,
) -> Tuple[bool, List[str], Dict[str, Any]]:
    """Validates that a newly trained/updated candidate outperforms the incumbent.

    Must exceed the incumbent by at least min_gain_margin on the primary evaluation metric.
    """
    rejection_reasons = []
    cand_score = candidate_metrics.get(primary_metric)
    base_score = baseline_metrics.get(primary_metric)

    if cand_score is None:
        rejection_reasons.append(f"Primary metric '{primary_metric}' missing from candidate metrics.")
        return False, rejection_reasons, {}

    if base_score is None:
        # No baseline exists (initial training), candidate automatically passes
        return True, [], {"gain": 0.0, "cand_score": cand_score}

    if higher_is_better:
        gain = cand_score - base_score
        passed = gain >= min_gain_margin
        if not passed:
            rejection_reasons.append(
                f"Candidate gain ({gain:.4f}) on '{primary_metric}' is below required margin ({min_gain_margin:.4f}). Candidate: {cand_score:.4f}, Incumbent: {base_score:.4f}"
            )
    else:
        gain = base_score - cand_score # Loss reduction
        passed = gain >= min_gain_margin
        if not passed:
            rejection_reasons.append(
                f"Candidate loss reduction ({gain:.4f}) on '{primary_metric}' is below required margin ({min_gain_margin:.4f}). Candidate: {cand_score:.4f}, Incumbent: {base_score:.4f}"
            )

    validation_details = {
        "primary_metric": primary_metric,
        "candidate_score": round(cand_score, 4),
        "baseline_score": round(base_score, 4),
        "gain": round(gain, 4),
        "required_margin": min_gain_margin,
        "passed": passed,
    }

    return passed, rejection_reasons, validation_details
