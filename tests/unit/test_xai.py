"""Unit tests for Explainable AI (SHAP, Permutation Importance, Error Slicing)."""

import unittest
import sys
from pathlib import Path
import numpy as np
from sklearn.ensemble import RandomForestClassifier

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.xai import (
    compute_shap_explanations,
    compute_permutation_importance,
    compute_error_slices,
    generate_xai_package,
)


class TestXAIEngine(unittest.TestCase):
    def setUp(self):
        np.random.seed(42)
        self.n_samples = 200
        self.n_features = 4
        self.feature_names = ["feat_0", "feat_1", "feat_2", "feat_3"]

        self.X = np.random.normal(0, 1, size=(self.n_samples, self.n_features))
        # feat_0 and feat_1 strongly predict y
        logits = 2.0 * self.X[:, 0] - 1.5 * self.X[:, 1] + 0.1 * np.random.normal(size=self.n_samples)
        self.y = (logits > 0).astype(int)

        self.model = RandomForestClassifier(n_estimators=20, random_state=42)
        self.model.fit(self.X, self.y)

    def test_compute_shap_explanations(self):
        """Verifies TreeSHAP correctly identifies the primary predictive features."""
        res = compute_shap_explanations(
            self.model,
            self.X,
            feature_names=self.feature_names,
            max_samples=100,
        )
        self.assertEqual(len(res.mean_abs_shap), self.n_features)
        self.assertIn("TreeExplainer", res.explainer_type)

        top_feats = [item["feature"] for item in res.top_features_by_shap]
        # feat_0 and feat_1 should be in top 2
        self.assertIn("feat_0", top_feats[:2])
        self.assertIn("feat_1", top_feats[:2])

    def test_compute_permutation_importance(self):
        """Verifies permutation importance produces valid means and stds."""
        res = compute_permutation_importance(
            self.model,
            self.X,
            self.y,
            feature_names=self.feature_names,
            n_repeats=3,
        )
        self.assertEqual(len(res.importances_mean), self.n_features)
        self.assertEqual(len(res.importances_std), self.n_features)
        # feat_0 importance should be strictly positive
        self.assertGreater(res.importances_mean["feat_0"], 0.0)

    def test_compute_error_slices(self):
        """Verifies error slicing locates sub-population error distributions."""
        y_pred = self.model.predict(self.X)
        res = compute_error_slices(
            self.y,
            y_pred,
            self.X,
            feature_names=self.feature_names,
        )
        self.assertEqual(res.total_samples, self.n_samples)
        self.assertGreaterEqual(res.total_errors, 0)
        self.assertIn("TP", res.confusion_breakdown)

    def test_generate_xai_package(self):
        """Verifies consolidated package generation."""
        pkg = generate_xai_package(
            self.model,
            self.X,
            self.y,
            feature_names=self.feature_names,
        )
        self.assertIsNotNone(pkg.shap_results)
        self.assertIsNotNone(pkg.permutation_results)
        self.assertIsNotNone(pkg.error_analysis)
        self.assertGreater(len(pkg.top_contributing_features), 0)


if __name__ == "__main__":
    unittest.main()
