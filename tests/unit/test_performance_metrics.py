"""Unit tests for predictive performance monitoring and degradation calculations."""

import unittest
import sys
from pathlib import Path
import numpy as np

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.monitoring.performance_metrics import (
    calculate_performance_degradation,
    calculate_window_performance,
    PerformanceEvidence,
)


class TestPerformanceMetrics(unittest.TestCase):
    """Verifies degradation math, label independence, and window evaluation."""

    def test_higher_is_better_degradation(self):
        """When accuracy drops from 0.80 to 0.70, degradation should be (0.80 - 0.70)/0.80 = 0.125."""
        baseline = {"accuracy": 0.80, "f1": 0.80}
        current = {"accuracy": 0.70, "f1": 0.72}

        deg = calculate_performance_degradation(baseline, current)
        self.assertAlmostEqual(deg["accuracy"], 0.125, places=3)
        self.assertAlmostEqual(deg["f1"], 0.100, places=3)

    def test_higher_is_better_improvement(self):
        """When f1 improves from 0.80 to 0.88, degradation should be negative."""
        baseline = {"f1": 0.80}
        current = {"f1": 0.88}

        deg = calculate_performance_degradation(baseline, current)
        self.assertAlmostEqual(deg["f1"], -0.100, places=3)

    def test_lower_is_better_degradation(self):
        """For loss/rmse/mae, higher current score represents degradation."""
        baseline = {"rmse": 1.0, "mae": 0.50}
        current = {"rmse": 1.5, "mae": 0.60}

        deg = calculate_performance_degradation(baseline, current)
        self.assertAlmostEqual(deg["rmse"], 0.50, places=3)
        self.assertAlmostEqual(deg["mae"], 0.20, places=3)

    def test_window_performance_without_labels(self):
        """When y_true is None or empty, strictly return labels_available=False and no degradation."""
        baseline = {"f1": 0.82}
        y_pred = np.array([0, 1, 0, 1])

        perf_evidence = calculate_window_performance(
            y_true=None,
            y_pred=y_pred,
            y_proba=None,
            baseline_metrics=baseline,
            task_type="binary_classification",
            primary_metric="f1",
        )

        self.assertFalse(perf_evidence.labels_available)
        self.assertIsNone(perf_evidence.current_metrics)
        self.assertIsNone(perf_evidence.degradation)
        self.assertEqual(perf_evidence.primary_degradation, 0.0)

    def test_window_performance_with_labels(self):
        """When y_true is present, evaluate classification and compute primary degradation."""
        y_true = np.array([0, 1, 0, 1, 1, 0, 1, 0])
        y_pred = np.array([0, 1, 0, 0, 1, 0, 1, 1])
        y_proba = np.array([
            [0.9, 0.1],
            [0.2, 0.8],
            [0.8, 0.2],
            [0.6, 0.4],
            [0.1, 0.9],
            [0.7, 0.3],
            [0.3, 0.7],
            [0.4, 0.6],
        ])

        baseline = {"f1": 0.90, "accuracy": 0.95}

        perf_evidence = calculate_window_performance(
            y_true=y_true,
            y_pred=y_pred,
            y_proba=y_proba,
            baseline_metrics=baseline,
            task_type="binary_classification",
            primary_metric="f1",
        )

        self.assertTrue(perf_evidence.labels_available)
        self.assertIsNotNone(perf_evidence.current_metrics)
        self.assertIn("f1", perf_evidence.current_metrics)
        self.assertIn("accuracy", perf_evidence.current_metrics)
        self.assertIsNotNone(perf_evidence.degradation)
        self.assertIn("f1", perf_evidence.degradation)


if __name__ == "__main__":
    unittest.main()
