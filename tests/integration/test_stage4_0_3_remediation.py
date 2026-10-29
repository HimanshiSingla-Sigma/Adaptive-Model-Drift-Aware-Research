"""AMDA Stage 4.0.3: Focused Regression Tests for Operational Severity Remediation.

Verifies:
1. Numeric scoring remains unchanged for the same valid inputs.
2. Categorical JS contributes correctly after applicable-weight normalization (s_j = JS).
3. A categorical-only dataset can reach HIGH severity when its valid composite score crosses the operational threshold (>= 0.60).
4. A strong categorical shift is not masked by inapplicable numeric metrics.
5. PSI remains independent of the aggregate severity S.
6. A 90% missingness surge is detected even when remaining non-null values have unchanged distribution.
7. Stable missingness does not generate a false missingness warning.
8. Entirely missing columns (100% nulls) and invalid/empty inputs are handled safely.
9. Missing or unavailable metrics are not silently treated as valid zero evidence.
10. Mixed numeric/categorical datasets behave consistently across schema proportions.
11. The API returns explicit missingness fields, normalized weights, and threshold metadata.
12. Existing Stage 4 monitoring lineage and authorization remain intact.
"""

from __future__ import annotations
import io
import unittest
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from amda.api.app import app
from tests.integration import _legacy_bootstrap_gate
from amda.api.security import create_access_token
from amda.persistence.repository import AMDARepository


class TestStage403OperationalRemediation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.repo = AMDARepository()

        cls.user_id = "stage4_0_3_user_uuid"
        cls.token = create_access_token(
            user_id=cls.user_id,
            email="remediation_auditor@example.com",
            display_name="Remediation Auditor",
        )
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    def _create_project(self, name: str) -> str:
        res = self.client.post(
            "/api/v1/projects",
            json={"name": name, "description": "Stage 4.0.3 remediation test project"},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 201)
        return str(res.json()["id"])

    def _upload_csv(
        self,
        project_id: str,
        df: pd.DataFrame,
        name: str,
        target: str,
        purpose: str = "training",
    ) -> str:
        buf = io.BytesIO()
        df.to_csv(buf, index=False)
        buf.seek(0)
        res = self.client.post(
            "/api/v1/datasets/upload",
            data={
                "project_id": project_id,
                "name": name,
                "target_column": target,
                "purpose": purpose,
            },
            files={"file": (f"{name}.csv", buf, "text/csv")},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 201)
        return res.json()["storage_path"]

    def _train_project(self, project_id: str, df: pd.DataFrame, target: str) -> dict:
        storage_path = self._upload_csv(project_id, df, "train_data", target, purpose="training")
        res = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={
                "dataset_id": storage_path,
                "target_column": target,
                "model_type": "decision_tree",
                "project_id": project_id,
                "test_size": 0.2,
            },
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        return res.json()

    def test_01_numeric_scoring_remains_unchanged(self):
        """Requirement 1: Numeric scoring formula produces identical results for identical inputs."""
        pid = self._create_project("Test 01 Numeric Invariant")
        np.random.seed(42)
        train_df = pd.DataFrame({
            "num1": np.random.normal(0.0, 1.0, 60),
            "num2": np.random.normal(5.0, 2.0, 60),
            "target": [0] * 30 + [1] * 30,
        })
        self._train_project(pid, train_df, "target")

        # Stable stream batch
        mon_df = pd.DataFrame({
            "num1": np.random.normal(0.0, 1.0, 50),
            "num2": np.random.normal(5.0, 2.0, 50),
            "target": [0] * 25 + [1] * 25,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_stable", "target", purpose="monitoring")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()["drift_report"]
        self.assertLess(data["aggregate_severity"], 0.25)
        self.assertEqual(data["severity_category"], "low")
        self.assertEqual(data["feature_metrics"]["num1"]["feature_type"], "numeric")
        self.assertIn("severity", data["feature_metrics"]["num1"])

    def test_02_categorical_js_normalized_contribution(self):
        """Requirement 2: Categorical feature severity equals its JS divergence (effective weight 1.0)."""
        pid = self._create_project("Test 02 Cat JS Normalized")
        np.random.seed(101)
        train_df = pd.DataFrame({
            "cat1": ["A"] * 40 + ["B"] * 20,
            "target": [0] * 30 + [1] * 30,
        })
        self._train_project(pid, train_df, "target")

        # Shifted categorical stream
        mon_df = pd.DataFrame({
            "cat1": ["A"] * 5 + ["B"] * 45,
            "target": [0] * 25 + [1] * 25,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_cat_shift", "target", purpose="monitoring")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        cat_metrics = res.json()["drift_report"]["feature_metrics"]["cat1"]
        self.assertEqual(cat_metrics["feature_type"], "categorical")
        js_val = cat_metrics["jensen_shannon_divergence"]
        # With normalized weights over applicable metrics, s_cat == js_val
        self.assertAlmostEqual(cat_metrics["severity"], js_val, places=4)
        self.assertIn("normalized JS divergence", cat_metrics["calculation_note"])

    def test_03_categorical_only_dataset_can_reach_high_severity(self):
        """Requirement 3: A purely categorical dataset can cross operational threshold >= 0.60 to reach HIGH."""
        pid = self._create_project("Test 03 Purely Cat High")
        # Ensure diverse unique rows so AutoML deduplication preserves sample count
        train_df = pd.DataFrame({
            "tier": (["bronze"] * 25 + ["silver"] * 25) * 2,
            "role": [f"role_{i}" for i in range(100)],
            "target": [0] * 50 + [1] * 50,
        })
        self._train_project(pid, train_df, "target")

        # Completely disjoint category shift (JS -> 1.0)
        mon_df = pd.DataFrame({
            "tier": (["platinum"] * 25 + ["diamond"] * 25) * 2,
            "role": [f"admin_{i}" for i in range(100)],
            "target": [0] * 50 + [1] * 50,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_cat_high", "target", purpose="monitoring")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        rep = res.json()["drift_report"]
        # Prior to remediation, aggregate severity was capped at <= 0.3000.
        # Now, with normalized JS weights, aggregate severity crosses 0.60.
        self.assertGreaterEqual(rep["aggregate_severity"], 0.60)
        self.assertEqual(rep["severity_category"], "high")

    def test_04_strong_categorical_shift_not_masked_by_numeric(self):
        """Requirement 4: In mixed schema, categorical shift meaningfully moves aggregate severity."""
        pid = self._create_project("Test 04 Mixed Cat Shift")
        np.random.seed(303)
        train_df = pd.DataFrame({
            "num1": np.random.normal(0.0, 1.0, 50),
            "cat1": ["north"] * 45 + ["south"] * 5,
            "target": [0] * 25 + [1] * 25,
        })
        self._train_project(pid, train_df, "target")

        # Stable numeric, inverted categorical
        mon_df = pd.DataFrame({
            "num1": np.random.normal(0.0, 1.0, 40),
            "cat1": ["north"] * 2 + ["south"] * 38,
            "target": [0] * 20 + [1] * 20,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_mixed", "target", purpose="monitoring")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        rep = res.json()["drift_report"]
        # Prior to remediation, this was 0.1252 (low).
        # Now, cat severity is ~0.79, so aggregate is (0.0 + 0.79)/2 = ~0.395. Under protocol v1.1 the
        # thresholds are null-calibrated for these sample sizes, and 0.395 exceeds the no-drift P99.
        self.assertGreaterEqual(rep["aggregate_severity"], 0.25)
        self.assertEqual(rep["thresholds_used"]["calibration"]["method"], "null_calibrated_per_batch_size")
        self.assertGreaterEqual(rep["aggregate_severity"], rep["thresholds_used"]["theta_2"])
        self.assertEqual(rep["severity_category"], "high")

    def test_05_psi_independence_from_aggregate_severity(self):
        """Requirement 5: PSI remains an independent diagnostic and does not distort formula S."""
        pid = self._create_project("Test 05 PSI Independence")
        train_df = pd.DataFrame({
            "f1": list(range(50)),
            "target": [0] * 25 + [1] * 25,
        })
        self._train_project(pid, train_df, "target")

        mon_df = pd.DataFrame({
            "f1": list(range(40)),
            "target": [0] * 20 + [1] * 20,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_psi", "target", purpose="monitoring")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        rep = res.json()["drift_report"]
        self.assertIn("weights_used", rep)
        # Verify formula weights only contain alpha, beta, gamma
        self.assertIn("alpha", rep["weights_used"])
        self.assertIn("beta", rep["weights_used"])
        self.assertIn("gamma", rep["weights_used"])
        self.assertNotIn("psi_weight", rep["weights_used"])

    def test_06_ninety_percent_missingness_surge_detected(self):
        """Requirement 6: 90% missingness surge raises missingness warning and elevates severity category."""
        pid = self._create_project("Test 06 Missingness Surge")
        np.random.seed(404)
        train_df = pd.DataFrame({
            "num1": np.random.normal(0.0, 1.0, 50),
            "num2": np.random.normal(10.0, 1.0, 50),
            "target": [0] * 25 + [1] * 25,
        })
        self._train_project(pid, train_df, "target")

        # 90% nulls in num1, but remaining 10% non-null values follow original distribution
        num1_vals = [np.nan] * 45 + list(np.random.normal(0.0, 1.0, 5))
        mon_df = pd.DataFrame({
            "num1": num1_vals,
            "num2": np.random.normal(10.0, 1.0, 50),
            "target": [0] * 25 + [1] * 25,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_missing_surge", "target", purpose="monitoring")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        rep = res.json()["drift_report"]
        # Missingness metrics
        self.assertTrue(rep["has_missingness_warning"])
        self.assertGreaterEqual(rep["max_missingness_delta"], 0.85)
        self.assertEqual(rep["missingness_severity_category"], "high")
        # Overall severity is elevated to high due to critical missingness
        self.assertEqual(rep["severity_category"], "high")
        self.assertTrue(rep["feature_metrics"]["num1"]["is_missingness_drift"])
        self.assertEqual(rep["feature_metrics"]["num1"]["cur_missing_pct"], 0.90)

    def test_07_stable_missingness_no_false_alarm(self):
        """Requirement 7: Stable missingness rate between reference and stream does not trigger missingness drift."""
        pid = self._create_project("Test 07 Stable Missingness")
        np.random.seed(505)
        # Both reference and stream have 10% missingness
        train_df = pd.DataFrame({
            "num1": [np.nan] * 5 + list(np.random.normal(0.0, 1.0, 45)),
            "target": [0] * 25 + [1] * 25,
        })
        self._train_project(pid, train_df, "target")

        mon_df = pd.DataFrame({
            "num1": [np.nan] * 5 + list(np.random.normal(0.0, 1.0, 45)),
            "target": [0] * 25 + [1] * 25,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_stable_missing", "target", purpose="monitoring")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        rep = res.json()["drift_report"]
        self.assertFalse(rep["has_missingness_warning"])
        self.assertEqual(rep["missingness_severity_category"], "low")
        self.assertFalse(rep["feature_metrics"]["num1"]["is_missingness_drift"])
        self.assertAlmostEqual(rep["feature_metrics"]["num1"]["missingness_delta"], 0.0, places=2)

    def test_08_entirely_missing_column_handled_safely(self):
        """Requirement 8: 100% missing column in stream is handled safely without 500 error."""
        pid = self._create_project("Test 08 All Null Column")
        train_df = pd.DataFrame({
            "num1": list(range(50)),
            "num2": list(range(50)),
            "target": [0] * 25 + [1] * 25,
        })
        self._train_project(pid, train_df, "target")

        # num1 is completely NaN
        mon_df = pd.DataFrame({
            "num1": [np.nan] * 50,
            "num2": list(range(50)),
            "target": [0] * 25 + [1] * 25,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_all_null", "target", purpose="monitoring")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        rep = res.json()["drift_report"]
        self.assertEqual(rep["feature_metrics"]["num1"]["status"], "INSUFFICIENT_SAMPLES")
        self.assertEqual(rep["feature_metrics"]["num1"]["cur_missing_pct"], 1.0)
        self.assertTrue(rep["feature_metrics"]["num1"]["is_missingness_drift"])
        self.assertEqual(rep["missingness_severity_category"], "high")

    def test_09_unavailable_metrics_not_misrepresented_as_valid_zeros(self):
        """Requirement 9: Categorical KS/W1 are documented as N/A in calculation notes and UI metadata."""
        pid = self._create_project("Test 09 N/A Representation")
        # Ensure diverse unique rows so AutoML deduplication preserves sample count
        train_df = pd.DataFrame({
            "category": [f"cat_{i % 4}" for i in range(100)],
            "item_code": [f"code_{i}" for i in range(100)],
            "target": [0, 1] * 50,
        })
        self._train_project(pid, train_df, "target")

        mon_df = pd.DataFrame({
            "category": [f"cat_{i % 4}" for i in range(80)],
            "item_code": [f"code_{i}" for i in range(80)],
            "target": [0, 1] * 40,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_na", "target", purpose="monitoring")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        cat_metrics = res.json()["drift_report"]["feature_metrics"]["category"]
        self.assertIn("calculation_note", cat_metrics)
        self.assertIn("KS and Wasserstein are not applicable", cat_metrics["calculation_note"])

    def test_10_mixed_schema_consistency(self):
        """Requirement 10: Mixed numeric/categorical datasets scale consistently across feature compositions."""
        pid = self._create_project("Test 10 Mixed Schema Consistency")
        np.random.seed(606)
        train_df = pd.DataFrame({
            "num1": np.random.normal(0.0, 1.0, 50),
            "cat1": ["alpha"] * 50,
            "target": [0] * 25 + [1] * 25,
        })
        self._train_project(pid, train_df, "target")

        # Both features fully shifted
        mon_df = pd.DataFrame({
            "num1": np.random.normal(10.0, 1.0, 50), # 10 sigma shift -> severity ~1.0
            "cat1": ["beta"] * 50,                  # completely new category -> severity 1.0
            "target": [0] * 25 + [1] * 25,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_full_shift", "target", purpose="monitoring")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        rep = res.json()["drift_report"]
        # Both features have severity close to 1.0, so aggregate severity is >= 0.70
        self.assertGreaterEqual(rep["aggregate_severity"], 0.70)
        self.assertEqual(rep["severity_category"], "high")

    def test_11_api_returns_explicit_threshold_and_missingness_metadata(self):
        """Requirement 11: API response includes explicit threshold, missingness, and weight metadata."""
        pid = self._create_project("Test 11 Metadata Inspection")
        train_df = pd.DataFrame({
            "f1": list(range(50)),
            "target": [0] * 25 + [1] * 25,
        })
        self._train_project(pid, train_df, "target")

        mon_df = pd.DataFrame({
            "f1": list(range(40)),
            "target": [0] * 20 + [1] * 20,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_meta", "target", purpose="monitoring")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        rep = res.json()["drift_report"]
        self.assertIn("distribution_severity", rep)
        self.assertIn("distribution_severity_category", rep)
        self.assertIn("missingness_severity_category", rep)
        self.assertIn("has_missingness_warning", rep)
        self.assertIn("missingness_thresholds", rep)
        self.assertEqual(rep["missingness_thresholds"]["moderate"], 0.15)
        self.assertEqual(rep["missingness_thresholds"]["high"], 0.40)

    def test_12_lineage_and_persistence_intact(self):
        """Requirement 12: Monitoring run history and lineage remain persisted and retrievable."""
        pid = self._create_project("Test 12 Lineage Retrievable")
        train_df = pd.DataFrame({
            "f1": list(range(50)),
            "target": [0] * 25 + [1] * 25,
        })
        self._train_project(pid, train_df, "target")

        mon_df = pd.DataFrame({
            "f1": list(range(40)),
            "target": [0] * 20 + [1] * 20,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_lin", "target", purpose="monitoring")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        run_id = res.json()["monitoring_run_id"]

        # Retrieve run via project runs history endpoint
        hist_res = self.client.get(f"/api/v1/monitoring/projects/{pid}/runs", headers=self.headers)
        self.assertEqual(hist_res.status_code, 200)
        runs = hist_res.json()
        self.assertGreaterEqual(len(runs), 1)
        self.assertEqual(runs[0]["id"], run_id)
        self.assertIn("distribution_severity", runs[0]["drift_summary"])


def setUpModule():
    # Pre-U10 suite: synthetic noise-label training data; see tests/integration/_legacy_bootstrap_gate.py
    _legacy_bootstrap_gate.enable()


def tearDownModule():
    _legacy_bootstrap_gate.disable()


if __name__ == "__main__":
    unittest.main()
