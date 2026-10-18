"""Continuous Monitoring Coordinator and Evidence Assembler."""

from __future__ import annotations
import time
from dataclasses import dataclass, asdict
from typing import Dict, Any, List, Optional
import pandas as pd
import numpy as np

from .windows import DataWindow
from .drift_metrics import calculate_feature_drift, FeatureDriftScore
from .severity import calculate_drift_severity, SeverityAssessment
from .performance_metrics import calculate_window_performance, PerformanceEvidence
from .staleness import calculate_model_staleness, StalenessEvidence


@dataclass
class MonitoringReport:
    monitoring_window_id: str
    reference_window_id: str
    sample_count: int
    schema_compatible: bool
    feature_drift_scores: List[FeatureDriftScore]
    severity: SeverityAssessment
    performance: PerformanceEvidence
    staleness: StalenessEvidence
    timestamp: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "monitoring_window_id": self.monitoring_window_id,
            "reference_window_id": self.reference_window_id,
            "sample_count": self.sample_count,
            "schema_compatible": self.schema_compatible,
            "feature_drift_scores": [s.to_dict() for s in self.feature_drift_scores],
            "severity": self.severity.to_dict(),
            "performance": self.performance.to_dict(),
            "staleness": self.staleness.to_dict(),
            "timestamp": self.timestamp,
        }


class ContinuousMonitor:
    """Computes mathematical monitoring evidence across reference and current windows."""

    def __init__(
        self,
        alpha_ks: float = 0.40,
        beta_w1: float = 0.30,
        gamma_js: float = 0.30,
        theta_1: float = 0.05,
        theta_2: float = 0.10,
    ):
        self.alpha_ks = alpha_ks
        self.beta_w1 = beta_w1
        self.gamma_js = gamma_js
        self.theta_1 = theta_1
        self.theta_2 = theta_2
        self.windows_processed = 0
        self.total_samples_processed = 0

    def evaluate_window(
        self,
        reference_window: DataWindow,
        current_window: DataWindow,
        model_predictor: Optional[Any] = None,
        baseline_metrics: Optional[Dict[str, float]] = None,
        feature_importance_weights: Optional[Dict[str, float]] = None,
    ) -> MonitoringReport:
        """Executes full mathematical monitoring evaluation across the window pair."""
        self.windows_processed += 1
        self.total_samples_processed += current_window.sample_count

        # 1. Feature Drift Calculation
        feature_drift_scores: List[FeatureDriftScore] = []
        for col in current_window.features.columns:
            if col in reference_window.features.columns:
                ref_series = reference_window.features[col].dropna().to_numpy()
                cur_series = current_window.features[col].dropna().to_numpy()
                if pd.api.types.is_numeric_dtype(reference_window.features[col]):
                    score = calculate_feature_drift(ref_series, cur_series, feature_name=col)
                    feature_drift_scores.append(score)

        # 2. Severity Assessment
        severity_assessment = calculate_drift_severity(
            feature_drift_scores=feature_drift_scores,
            alpha_ks=self.alpha_ks,
            beta_w1=self.beta_w1,
            gamma_js=self.gamma_js,
            theta_1=self.theta_1,
            theta_2=self.theta_2,
            feature_importance_weights=feature_importance_weights,
        )

        # 3. Performance Monitoring (when labels exist)
        y_pred = None
        y_proba = None
        if model_predictor is not None:
            try:
                y_pred = model_predictor.predict(current_window.features)
                y_proba = model_predictor.predict_proba(current_window.features)
            except Exception:
                y_pred = None
                y_proba = None

        if y_pred is not None:
            performance_evidence = calculate_window_performance(
                y_true=current_window.labels,
                y_pred=y_pred,
                y_proba=y_proba,
                baseline_metrics=baseline_metrics,
            )
        else:
            performance_evidence = calculate_window_performance(
                y_true=None,
                y_pred=np.array([]),
                y_proba=None,
                baseline_metrics=baseline_metrics,
            )

        # 4. Staleness Assessment
        staleness_evidence = calculate_model_staleness(
            windows_since_training=self.windows_processed,
            samples_since_training=self.total_samples_processed,
            current_severity=severity_assessment.aggregate_severity,
            performance_degradation=performance_evidence.primary_degradation,
        )

        timestamp_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        return MonitoringReport(
            monitoring_window_id=current_window.window_id,
            reference_window_id=reference_window.window_id,
            sample_count=current_window.sample_count,
            schema_compatible=True,
            feature_drift_scores=feature_drift_scores,
            severity=severity_assessment,
            performance=performance_evidence,
            staleness=staleness_evidence,
            timestamp=timestamp_str,
        )
