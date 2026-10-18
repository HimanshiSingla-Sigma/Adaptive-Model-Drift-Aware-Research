"""Unit tests for Mathematical Drift Metrics and Severity Assessment."""

import unittest
import sys
from pathlib import Path
import numpy as np

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.monitoring import (
    kolmogorov_smirnov_statistic,
    wasserstein_1_distance,
    jensen_shannon_divergence,
    population_stability_index,
    calculate_feature_drift,
    calculate_drift_severity,
)


class TestDriftMetrics(unittest.TestCase):
    def setUp(self):
        np.random.seed(42)
        self.ref_data = np.random.normal(0.0, 1.0, 1000)
        self.identical_cur = np.random.normal(0.0, 1.0, 1000)
        self.moderate_cur = np.random.normal(0.3, 1.0, 1000)
        self.severe_cur = np.random.normal(2.0, 1.5, 1000)

    def test_ks_statistic_identical_distributions(self):
        # Two samples from N(0, 1) should yield low D_KS and high p-value
        d_ks, p_val = kolmogorov_smirnov_statistic(self.ref_data, self.identical_cur)
        self.assertLess(d_ks, 0.10)
        self.assertGreater(p_val, 0.05)

    def test_ks_statistic_shifted_distributions(self):
        # Shifted distribution should yield high D_KS and very small p-value
        d_ks, p_val = kolmogorov_smirnov_statistic(self.ref_data, self.severe_cur)
        self.assertGreater(d_ks, 0.40)
        self.assertLess(p_val, 1e-5)

    def test_wasserstein_distance_properties(self):
        w_ident = wasserstein_1_distance(self.ref_data, self.identical_cur)
        w_severe = wasserstein_1_distance(self.ref_data, self.severe_cur)

        self.assertGreaterEqual(w_ident, 0.0)
        self.assertLessEqual(w_ident, 1.0)
        self.assertGreater(w_severe, w_ident)
        self.assertLessEqual(w_severe, 1.0)

    def test_jensen_shannon_divergence_properties(self):
        js_ident = jensen_shannon_divergence(self.ref_data, self.identical_cur)
        js_severe = jensen_shannon_divergence(self.ref_data, self.severe_cur)

        self.assertGreaterEqual(js_ident, 0.0)
        self.assertLessEqual(js_ident, 1.0)
        self.assertGreater(js_severe, js_ident)

        # Symmetry test: JS(P, Q) == JS(Q, P)
        js_pq = jensen_shannon_divergence(self.ref_data, self.severe_cur)
        js_qp = jensen_shannon_divergence(self.severe_cur, self.ref_data)
        self.assertAlmostEqual(js_pq, js_qp, places=4)

    def test_population_stability_index_properties(self):
        psi_ident = population_stability_index(self.ref_data, self.identical_cur)
        psi_severe = population_stability_index(self.ref_data, self.severe_cur)

        self.assertLess(psi_ident, 0.10) # Stable
        self.assertGreater(psi_severe, 0.25) # Significant shift

    def test_feature_drift_calculation(self):
        score_stable = calculate_feature_drift(self.ref_data, self.identical_cur, "feature_stable")
        self.assertFalse(score_stable.is_ks_drift)
        self.assertFalse(score_stable.is_psi_drift)

        score_drift = calculate_feature_drift(self.ref_data, self.severe_cur, "feature_drift")
        self.assertTrue(score_drift.is_ks_drift)
        self.assertTrue(score_drift.is_psi_drift)

    def test_drift_severity_assessment(self):
        score_low = calculate_feature_drift(self.ref_data, self.identical_cur, "feat1")
        sev_low = calculate_drift_severity([score_low], theta_1=0.05, theta_2=0.10)
        self.assertEqual(sev_low.severity_category, "low")
        self.assertLess(sev_low.aggregate_severity, 0.05)

        score_high = calculate_feature_drift(self.ref_data, self.severe_cur, "feat2")
        sev_high = calculate_drift_severity([score_high], theta_1=0.05, theta_2=0.10)
        self.assertEqual(sev_high.severity_category, "high")
        self.assertGreaterEqual(sev_high.aggregate_severity, 0.10)


if __name__ == "__main__":
    unittest.main()
