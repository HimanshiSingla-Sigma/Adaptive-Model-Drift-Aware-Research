"""AMDA Mathematical Monitoring Package."""

from .drift_metrics import (
    kolmogorov_smirnov_statistic,
    wasserstein_1_distance,
    jensen_shannon_divergence,
    population_stability_index,
    calculate_feature_drift,
    FeatureDriftScore,
)
from .performance_metrics import (
    calculate_performance_degradation,
    calculate_window_performance,
    PerformanceEvidence,
)
from .severity import calculate_drift_severity, SeverityAssessment
from .staleness import calculate_model_staleness, StalenessEvidence
from .windows import WindowManager, DataWindow
from .monitor import ContinuousMonitor, MonitoringReport

__all__ = [
    "kolmogorov_smirnov_statistic",
    "wasserstein_1_distance",
    "jensen_shannon_divergence",
    "population_stability_index",
    "calculate_feature_drift",
    "FeatureDriftScore",
    "calculate_performance_degradation",
    "calculate_window_performance",
    "PerformanceEvidence",
    "calculate_drift_severity",
    "SeverityAssessment",
    "calculate_model_staleness",
    "StalenessEvidence",
    "WindowManager",
    "DataWindow",
    "ContinuousMonitor",
    "MonitoringReport",
]
