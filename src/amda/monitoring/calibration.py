"""Null-calibrated drift severity thresholds (protocol v1.1, decision U1).

theta_1 / theta_2 are the 95th / 99th percentiles of the per-feature severity
s_j = w_ks * KS + w_w * W1_norm + w_js * JS_distance under NO drift, estimated by a
deterministic Monte-Carlo simulation (N(0,1) vs N(0,1), seed 42) that uses the
production metric code. Sample sizes are snapped to a fixed grid and cached.
"""

from __future__ import annotations
from functools import lru_cache
from typing import Dict, Tuple

import numpy as np

from .drift_metrics import calculate_feature_drift

# Geometric grid of sample sizes; requests snap DOWN to the nearest grid size
# (smaller samples have a wider null, so snapping down is conservative).
_SIZE_GRID: Tuple[int, ...] = (5, 10, 20, 30, 50, 75, 100, 150, 200, 300, 500, 750, 1000, 2000, 5000)


def _snap(n: int) -> int:
    n = max(int(n), _SIZE_GRID[0])
    eligible = [g for g in _SIZE_GRID if g <= n]
    return eligible[-1]


@lru_cache(maxsize=256)
def _null_thresholds(
    n_ref: int,
    n_cur: int,
    weights: Tuple[float, float, float],
    low_pct: float,
    high_pct: float,
    draws: int,
    seed: int,
) -> Tuple[float, float]:
    rng = np.random.default_rng(seed)
    w_ks, w_w, w_js = weights
    scores = np.empty(draws)
    for i in range(draws):
        s = calculate_feature_drift(rng.normal(0.0, 1.0, n_ref), rng.normal(0.0, 1.0, n_cur), "null")
        scores[i] = w_ks * s.ks_statistic + w_w * s.wasserstein_distance + w_js * s.jensen_shannon_divergence
    return float(np.percentile(scores, low_pct)), float(np.percentile(scores, high_pct))


def calibrated_severity_thresholds(
    n_reference: int,
    n_current: int,
    weights: Tuple[float, float, float] = (0.40, 0.30, 0.30),
    low_percentile: float = 95.0,
    high_percentile: float = 99.0,
    draws: int = 300,
    seed: int = 42,
) -> Dict[str, object]:
    """Returns {'theta_1', 'theta_2', ...provenance} for the given reference / batch sizes."""
    n_ref, n_cur = _snap(n_reference), _snap(n_current)
    theta_1, theta_2 = _null_thresholds(
        n_ref, n_cur, tuple(float(w) for w in weights), float(low_percentile), float(high_percentile), int(draws), int(seed)
    )
    return {
        "method": "null_calibrated_per_batch_size",
        "theta_1": round(theta_1, 4),
        "theta_2": round(theta_2, 4),
        "percentiles": [low_percentile, high_percentile],
        "grid_sizes": {"reference": n_ref, "current": n_cur},
        "draws": draws,
        "seed": seed,
    }
