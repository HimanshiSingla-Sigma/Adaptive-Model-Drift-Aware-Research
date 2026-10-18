"""Model Staleness Quantification inspired by CARA (Mahadevan & Mathioudakis 2023)."""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Dict, Any, Optional


@dataclass(frozen=True)
class StalenessEvidence:
    windows_since_training: int
    samples_since_training: int
    cumulative_drift_score: float
    is_performance_stale: bool
    staleness_score: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "windows_since_training": self.windows_since_training,
            "samples_since_training": self.samples_since_training,
            "cumulative_drift_score": round(self.cumulative_drift_score, 4),
            "is_performance_stale": self.is_performance_stale,
            "staleness_score": round(self.staleness_score, 4),
        }


def calculate_model_staleness(
    windows_since_training: int,
    samples_since_training: int,
    current_severity: float,
    performance_degradation: float = 0.0,
    max_acceptable_windows: int = 20,
) -> StalenessEvidence:
    """Calculates model staleness score based on age, observed volume, and degradation."""
    # Normalized time staleness: [0, 1]
    time_factor = min(1.0, windows_since_training / max(max_acceptable_windows, 1))

    # Staleness score combines time decay, cumulative drift, and verified degradation
    staleness_score = 0.3 * time_factor + 0.3 * min(1.0, current_severity * 5) + 0.4 * max(0.0, min(1.0, performance_degradation * 5))

    is_perf_stale = bool(performance_degradation > 0.10 or windows_since_training >= max_acceptable_windows)

    return StalenessEvidence(
        windows_since_training=windows_since_training,
        samples_since_training=samples_since_training,
        cumulative_drift_score=current_severity,
        is_performance_stale=is_perf_stale,
        staleness_score=staleness_score,
    )
