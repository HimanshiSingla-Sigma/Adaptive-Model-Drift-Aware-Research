"""Mathematical Drift Metrics: Kolmogorov-Smirnov, Wasserstein, Jensen-Shannon, PSI."""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Dict, Any, Optional, Tuple, Union
import numpy as np
from scipy import stats
from scipy.spatial.distance import jensenshannon


@dataclass(frozen=True)
class FeatureDriftScore:
    feature_name: str
    ks_statistic: float
    ks_p_value: float
    wasserstein_distance: float
    jensen_shannon_divergence: float
    population_stability_index: float
    is_ks_drift: bool
    is_psi_drift: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "feature_name": self.feature_name,
            "ks_statistic": round(self.ks_statistic, 4),
            "ks_p_value": round(self.ks_p_value, 5),
            "wasserstein_distance": round(self.wasserstein_distance, 4),
            "jensen_shannon_divergence": round(self.jensen_shannon_divergence, 4),
            "population_stability_index": round(self.population_stability_index, 4),
            "is_ks_drift": self.is_ks_drift,
            "is_psi_drift": self.is_psi_drift,
        }


def kolmogorov_smirnov_statistic(
    reference: np.ndarray,
    current: np.ndarray,
) -> Tuple[float, float]:
    """Computes the two-sample Kolmogorov-Smirnov statistic D_KS and asymptotic p-value."""
    ref = np.asarray(reference).flatten()
    cur = np.asarray(current).flatten()

    ref = ref[~np.isnan(ref)]
    cur = cur[~np.isnan(cur)]

    if len(ref) == 0 or len(cur) == 0:
        return 0.0, 1.0

    # Constant feature check
    if np.all(ref == ref[0]) and np.all(cur == cur[0]):
        if ref[0] == cur[0]:
            return 0.0, 1.0
        return 1.0, 0.0

    res = stats.ks_2samp(ref, cur)
    ks_stat = float(res.statistic)
    p_val = float(res.pvalue)

    return ks_stat, p_val


def wasserstein_1_distance(
    reference: np.ndarray,
    current: np.ndarray,
    normalization: str = "pooled_range",
    epsilon: float = 1e-7,
) -> float:
    """Computes empirical Wasserstein-1 distance normalized to [0, 1] range."""
    ref = np.asarray(reference).flatten()
    cur = np.asarray(current).flatten()

    ref = ref[~np.isnan(ref)]
    cur = cur[~np.isnan(cur)]

    if len(ref) == 0 or len(cur) == 0:
        return 0.0

    raw_w1 = float(stats.wasserstein_distance(ref, cur))

    if normalization == "pooled_range":
        pooled = np.concatenate([ref, cur])
        pooled_range = float(np.max(pooled) - np.min(pooled))
        if pooled_range < epsilon:
            return 0.0
        normalized_w1 = min(1.0, raw_w1 / (pooled_range + epsilon))
        return normalized_w1
    elif normalization == "pooled_std":
        pooled = np.concatenate([ref, cur])
        pooled_std = float(np.std(pooled, ddof=1))
        if pooled_std < epsilon:
            return 0.0
        return float(raw_w1 / (pooled_std + epsilon))

    return raw_w1


def jensen_shannon_divergence(
    reference: np.ndarray,
    current: np.ndarray,
    num_bins: int = 10,
    base: int = 2,
    smoothing: float = 1e-7,
) -> float:
    """Computes bounded Jensen-Shannon divergence over empirical histograms."""
    ref = np.asarray(reference).flatten()
    cur = np.asarray(current).flatten()

    ref = ref[~np.isnan(ref)]
    cur = cur[~np.isnan(cur)]

    if len(ref) == 0 or len(cur) == 0:
        return 0.0

    pooled = np.concatenate([ref, cur])
    min_val, max_val = np.min(pooled), np.max(pooled)

    if min_val == max_val:
        return 0.0

    bin_edges = np.linspace(min_val, max_val, num_bins + 1)
    p_counts, _ = np.histogram(ref, bins=bin_edges)
    q_counts, _ = np.histogram(cur, bins=bin_edges)

    # Additive Laplace smoothing
    p_prob = (p_counts + smoothing) / np.sum(p_counts + smoothing)
    q_prob = (q_counts + smoothing) / np.sum(q_counts + smoothing)

    # scipy.spatial.distance.jensenshannon returns the distance (square root of JS divergence)
    js_distance = float(jensenshannon(p_prob, q_prob, base=base))
    return js_distance


def population_stability_index(
    reference: np.ndarray,
    current: np.ndarray,
    num_bins: int = 10,
    smoothing: float = 1e-4,
) -> float:
    """Computes Population Stability Index using reference-derived quantile bins."""
    ref = np.asarray(reference).flatten()
    cur = np.asarray(current).flatten()

    ref = ref[~np.isnan(ref)]
    cur = cur[~np.isnan(cur)]

    if len(ref) == 0 or len(cur) == 0:
        return 0.0

    # Create quantile bins on reference
    quantiles = np.linspace(0, 100, num_bins + 1)
    bin_edges = np.percentile(ref, quantiles)
    bin_edges[0] = -np.inf
    bin_edges[-1] = np.inf

    # Ensure strictly increasing bins
    for i in range(1, len(bin_edges) - 1):
        if bin_edges[i] <= bin_edges[i - 1]:
            bin_edges[i] = bin_edges[i - 1] + 1e-5

    ref_counts, _ = np.histogram(ref, bins=bin_edges)
    cur_counts, _ = np.histogram(cur, bins=bin_edges)

    ref_pct = (ref_counts + smoothing) / np.sum(ref_counts + smoothing)
    cur_pct = (cur_counts + smoothing) / np.sum(cur_counts + smoothing)

    psi_val = float(np.sum((cur_pct - ref_pct) * np.log(cur_pct / ref_pct)))
    return max(0.0, psi_val)


def calculate_feature_drift(
    reference: np.ndarray,
    current: np.ndarray,
    feature_name: str,
    alpha_ks: float = 0.05,
    psi_threshold: float = 0.10,
) -> FeatureDriftScore:
    """Calculates all 4 drift metrics for a single continuous feature."""
    ks_stat, p_val = kolmogorov_smirnov_statistic(reference, current)
    w1 = wasserstein_1_distance(reference, current)
    js = jensen_shannon_divergence(reference, current)
    psi = population_stability_index(reference, current)

    is_ks_drift = bool(p_val < alpha_ks)
    is_psi_drift = bool(psi >= psi_threshold)

    return FeatureDriftScore(
        feature_name=feature_name,
        ks_statistic=ks_stat,
        ks_p_value=p_val,
        wasserstein_distance=w1,
        jensen_shannon_divergence=js,
        population_stability_index=psi,
        is_ks_drift=is_ks_drift,
        is_psi_drift=is_psi_drift,
    )
