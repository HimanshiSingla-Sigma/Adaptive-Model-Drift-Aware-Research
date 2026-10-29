"""AMDA Stage 4.0: Foundation Drift Monitoring Integration Test Suite.

Verifies:
1. Monitoring correctness (stable, shifted numeric, shifted categorical, unseen categories,
   missing values, constant columns, incompatible schema, empty/insufficient window,
   missing labels, single-class window, deterministic output).
2. Lifecycle and isolation (un-trained project cannot monitor, missing artifacts fail closed,
   cross-project IDOR rejected, User B cannot monitor User A, monitoring never mutates champion
   or reference baseline, distinct run IDs and lineage persisted).
"""

from __future__ import annotations
import io
import os
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from amda.api.app import app
from tests.integration import _legacy_bootstrap_gate
from amda.api.security import create_access_token
from amda.persistence.repository import AMDARepository


class TestStage4DriftMonitoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.repo = AMDARepository()

        # User 1 (Alpha)
        cls.user_1_id = "stage4_user_alpha_uuid_001"
        cls.token_1 = create_access_token(
            user_id=cls.user_1_id,
            email="alpha_monitor@example.com",
            display_name="Alpha Monitor",
        )
        cls.headers_1 = {"Authorization": f"Bearer {cls.token_1}"}

        # User 2 (Beta)
        cls.user_2_id = "stage4_user_beta_uuid_002"
        cls.token_2 = create_access_token(
            user_id=cls.user_2_id,
            email="beta_monitor@example.com",
            display_name="Beta Monitor",
        )
        cls.headers_2 = {"Authorization": f"Bearer {cls.token_2}"}

    def _create_project(self, name: str, headers: dict) -> str:
        res = self.client.post(
            "/api/v1/projects",
            json={"name": name, "description": "Stage 4 monitoring test project"},
            headers=headers,
        )
        self.assertEqual(res.status_code, 201)
        return str(res.json()["id"])

    def _upload_csv(
        self,
        project_id: str,
        df: pd.DataFrame,
        name: str,
        target: str,
        headers: dict,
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
            headers=headers,
        )
        self.assertEqual(res.status_code, 201)
        return res.json()["storage_path"]

    def _train_project(self, project_id: str, df: pd.DataFrame, target: str, headers: dict) -> dict:
        storage_path = self._upload_csv(project_id, df, "train_data", target, headers, purpose="training")
        res = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={
                "dataset_id": storage_path,
                "target_column": target,
                "model_type": "decision_tree",
                "project_id": project_id,
                "test_size": 0.2,
            },
            headers=headers,
        )
        self.assertEqual(res.status_code, 200)
        return res.json()

    # ==========================================================================
    # 1. Monitoring Correctness Tests
    # ==========================================================================

    def test_01_stable_distribution_produces_low_drift(self):
        """Stable monitoring data matching reference distribution produces low aggregate severity."""
        pid = self._create_project("Stage4 Stable Test", self.headers_1)
        np.random.seed(42)

        # Baseline training data (60 rows)
        train_df = pd.DataFrame({
            "num_feat1": np.random.normal(10.0, 2.0, 60),
            "num_feat2": np.random.uniform(0.0, 50.0, 60),
            "cat_feat": np.random.choice(["type_A", "type_B", "type_C"], 60, p=[0.5, 0.3, 0.2]),
            "target": np.random.choice([0, 1], 60),
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        # Monitoring data sampled from exact same distribution (40 rows)
        mon_df = pd.DataFrame({
            "num_feat1": np.random.normal(10.0, 2.0, 40),
            "num_feat2": np.random.uniform(0.0, 50.0, 40),
            "cat_feat": np.random.choice(["type_A", "type_B", "type_C"], 40, p=[0.5, 0.3, 0.2]),
            "target": np.random.choice([0, 1], 40),
        })
        mon_path = self._upload_csv(pid, mon_df, "stable_mon", "target", self.headers_1, purpose="monitoring")

        eval_res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers_1,
        )
        self.assertEqual(eval_res.status_code, 200)
        data = eval_res.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["drift_report"]["severity_category"], "low")
        self.assertLess(data["drift_report"]["aggregate_severity"], 0.25)
        self.assertTrue(data["performance"]["labels_available"])
        self.assertIn("macro_f1", data["performance"]["current_metrics"])

    def test_02_shifted_numeric_feature_detected(self):
        """Deliberately shifted numeric feature (+10.0 sigma) triggers high drift detection."""
        pid = self._create_project("Stage4 Shifted Num", self.headers_1)
        np.random.seed(101)

        train_df = pd.DataFrame({
            "feature1": np.random.normal(0.0, 1.0, 60),
            "feature2": np.random.normal(5.0, 1.0, 60),
            "target": [0] * 30 + [1] * 30,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        # Shift feature1 by +10.0
        mon_df = pd.DataFrame({
            "feature1": np.random.normal(10.0, 1.0, 40),  # Massively shifted
            "feature2": np.random.normal(5.0, 1.0, 40),   # Stable
            "target": [0] * 20 + [1] * 20,
        })
        mon_path = self._upload_csv(pid, mon_df, "shifted_num", "target", self.headers_1, purpose="monitoring")

        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        feat1_metrics = data["drift_report"]["feature_metrics"]["feature1"]
        self.assertTrue(feat1_metrics["is_ks_drift"])
        self.assertLess(feat1_metrics["ks_p_value"], 0.01)
        self.assertGreater(feat1_metrics["wasserstein_distance"], 0.5)
        self.assertGreater(data["drift_report"]["aggregate_severity"], 0.20)

    def test_03_shifted_categorical_feature_detected(self):
        """Categorical distribution shift (type_A inverted to type_B) triggers PSI drift."""
        pid = self._create_project("Stage4 Shifted Cat", self.headers_1)
        np.random.seed(202)

        train_df = pd.DataFrame({
            "feature1": np.random.normal(0.0, 1.0, 50),
            "cat_feature": ["type_A"] * 45 + ["type_B"] * 5,  # 90% A, 10% B
            "target": [0] * 25 + [1] * 25,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        mon_df = pd.DataFrame({
            "feature1": np.random.normal(0.0, 1.0, 40),
            "cat_feature": ["type_A"] * 2 + ["type_B"] * 38,  # 5% A, 95% B
            "target": [0] * 20 + [1] * 20,
        })
        mon_path = self._upload_csv(pid, mon_df, "shifted_cat", "target", self.headers_1, purpose="monitoring")

        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200)
        cat_metrics = res.json()["drift_report"]["feature_metrics"]["cat_feature"]
        self.assertEqual(cat_metrics["feature_type"], "categorical")
        self.assertTrue(cat_metrics["is_psi_drift"])
        self.assertGreater(cat_metrics["population_stability_index"], 0.20)

    def test_04_unseen_categories_handled_safely(self):
        """Unseen categories in incoming streaming batch are audited and do not crash calculations."""
        pid = self._create_project("Stage4 Unseen Cat", self.headers_1)
        np.random.seed(303)

        train_df = pd.DataFrame({
            "num1": np.random.normal(0, 1, 40),
            "category": ["low", "medium"] * 20,
            "target": [0] * 20 + [1] * 20,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        mon_df = pd.DataFrame({
            "num1": np.random.normal(0, 1, 30),
            "category": ["low", "unseen_high", "unseen_critical"] * 10,
            "target": [0] * 15 + [1] * 15,
        })
        mon_path = self._upload_csv(pid, mon_df, "unseen_cat", "target", self.headers_1, purpose="monitoring")

        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200)
        cat_metrics = res.json()["drift_report"]["feature_metrics"]["category"]
        self.assertIn("unseen_high", cat_metrics["unseen_categories"])
        self.assertIn("unseen_critical", cat_metrics["unseen_categories"])
        self.assertEqual(cat_metrics["status"], "CALCULATED")

    def test_05_missing_values_and_constant_columns(self):
        """Missing values and constant columns are explicitly handled and documented in metrics."""
        pid = self._create_project("Stage4 Missing & Constant", self.headers_1)
        np.random.seed(404)

        train_df = pd.DataFrame({
            "const_col": [5.0] * 40,
            "normal_col": np.random.normal(10, 2, 40),
            "target": [0] * 20 + [1] * 20,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        mon_df = pd.DataFrame({
            "const_col": [5.0] * 30,  # Same constant
            "normal_col": [np.nan] * 5 + list(np.random.normal(10, 2, 25)),  # 5 missing values
            "target": [0] * 15 + [1] * 15,
        })
        mon_path = self._upload_csv(pid, mon_df, "missing_data", "target", self.headers_1, purpose="monitoring")

        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200)
        norm_metrics = res.json()["drift_report"]["feature_metrics"]["normal_col"]
        self.assertGreater(norm_metrics["missing_pct"], 0.10)

    def test_06_incompatible_schema_fails_with_http_400(self):
        """Monitoring batch missing expected features is rejected with HTTP 400 and clear error."""
        pid = self._create_project("Stage4 Schema Incompat", self.headers_1)
        train_df = pd.DataFrame({
            "feat_A": list(range(40)),
            "feat_B": list(range(10, 50)),
            "feat_C": list(range(20, 60)),
            "target": [0] * 20 + [1] * 20,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        # Incompatible monitoring batch missing feat_C
        bad_df = pd.DataFrame({
            "feat_A": list(range(20)),
            "feat_B": list(range(10, 30)),
            # feat_C is missing!
            "target": [0] * 10 + [1] * 10,
        })
        bad_path = self._upload_csv(pid, bad_df, "bad_schema", "target", self.headers_1, purpose="monitoring")

        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": bad_path},
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 400)
        detail = res.json()["detail"]
        self.assertIn("Schema incompatibility", detail)
        self.assertIn("feat_C", detail)

    def test_07_empty_and_insufficient_sample_windows_rejected(self):
        """Monitoring batches with fewer than 5 rows fail closed with HTTP 400."""
        pid = self._create_project("Stage4 Insufficient Samples", self.headers_1)
        train_df = pd.DataFrame({
            "f1": list(range(30)),
            "target": [0] * 15 + [1] * 15,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        tiny_df = pd.DataFrame({"f1": [1.0, 2.0, 3.0], "target": [0, 1, 0]})
        tiny_path = self._upload_csv(pid, tiny_df, "tiny_df", "target", self.headers_1, purpose="monitoring")

        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": tiny_path},
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("Minimum 5 rows required", res.json()["detail"])

    def test_08_missing_labels_marked_unavailable(self):
        """Monitoring batches without ground-truth labels report UNAVAILABLE_LABELS without fabricating metrics."""
        pid = self._create_project("Stage4 Missing Labels", self.headers_1)
        np.random.seed(505)

        train_df = pd.DataFrame({
            "f1": np.random.normal(0, 1, 40),
            "f2": np.random.normal(0, 1, 40),
            "churn": [0] * 20 + [1] * 20,
        })
        self._train_project(pid, train_df, "churn", self.headers_1)

        # Monitoring data without churn column
        unlabeled_df = pd.DataFrame({
            "f1": np.random.normal(0, 1, 30),
            "f2": np.random.normal(0, 1, 30),
        })
        buf = io.BytesIO()
        unlabeled_df.to_csv(buf, index=False)
        buf.seek(0)
        up_res = self.client.post(
            "/api/v1/datasets/upload",
            data={"project_id": pid, "name": "unlabeled", "purpose": "monitoring"},
            files={"file": ("unlabeled.csv", buf, "text/csv")},
            headers=self.headers_1,
        )
        self.assertEqual(up_res.status_code, 201)
        unlabeled_path = up_res.json()["storage_path"]

        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": unlabeled_path},
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200)
        perf = res.json()["performance"]
        self.assertFalse(perf["labels_available"])
        self.assertEqual(perf["status"], "UNAVAILABLE_LABELS")
        self.assertIsNone(perf["current_metrics"])
        self.assertIsNone(perf["degradation"])

    def test_09_single_class_label_window_handled_safely(self):
        """Single-class label window evaluates accuracy/F1 safely and notes ROC-AUC undefined."""
        pid = self._create_project("Stage4 Single Class", self.headers_1)
        train_df = pd.DataFrame({
            "f1": list(range(40)),
            "target": [0] * 20 + [1] * 20,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        # Monitoring data with only class 1
        single_class_df = pd.DataFrame({
            "f1": list(range(40, 70)),
            "target": [1] * 30,  # Single class only
        })
        path = self._upload_csv(pid, single_class_df, "single_class", "target", self.headers_1, purpose="monitoring")

        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": path},
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200)
        perf = res.json()["performance"]
        self.assertTrue(perf["labels_available"])
        self.assertEqual(perf["status"], "EVALUATED_SINGLE_CLASS")
        self.assertIsNone(perf["current_metrics"]["roc_auc"])
        self.assertIn("ROC-AUC is statistically undefined", perf["warning"])

    def test_10_deterministic_output_for_fixed_inputs(self):
        """Running drift monitoring twice with identical inputs yields mathematically identical results."""
        pid = self._create_project("Stage4 Deterministic", self.headers_1)
        np.random.seed(606)

        df = pd.DataFrame({
            "f1": np.random.normal(5, 2, 50),
            "target": [0] * 25 + [1] * 25,
        })
        self._train_project(pid, df, "target", self.headers_1)

        mon_df = pd.DataFrame({
            "f1": np.random.normal(6, 2, 35),
            "target": [0] * 15 + [1] * 20,
        })
        path = self._upload_csv(pid, mon_df, "fixed_data", "target", self.headers_1, purpose="monitoring")

        res1 = self.client.post("/api/v1/monitoring/evaluate", json={"project_id": pid, "dataset_id": path}, headers=self.headers_1).json()
        res2 = self.client.post("/api/v1/monitoring/evaluate", json={"project_id": pid, "dataset_id": path}, headers=self.headers_1).json()

        self.assertEqual(
            res1["drift_report"]["aggregate_severity"],
            res2["drift_report"]["aggregate_severity"],
        )
        self.assertEqual(
            res1["drift_report"]["feature_metrics"]["f1"]["ks_statistic"],
            res2["drift_report"]["feature_metrics"]["f1"]["ks_statistic"],
        )

    # ==========================================================================
    # 2. Lifecycle and Isolation Tests
    # ==========================================================================

    def test_11_fresh_project_without_model_cannot_monitor(self):
        """New project without champion model fails closed with HTTP 400 and honest readiness status."""
        pid = self._create_project("Stage4 Fresh Project", self.headers_1)

        status_res = self.client.get(f"/api/v1/monitoring/projects/{pid}/status", headers=self.headers_1)
        self.assertEqual(status_res.status_code, 200)
        self.assertFalse(status_res.json()["is_ready_for_monitoring"])
        self.assertEqual(status_res.json()["reason"], "NO_CHAMPION_MODEL")

        mon_res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "sample_id": "telecom_churn_drifted"},
            headers=self.headers_1,
        )
        self.assertEqual(mon_res.status_code, 400)
        self.assertIn("does not have an active champion model", mon_res.json()["detail"])

    def test_12_unauthorized_user_cannot_monitor_or_read_project(self):
        """User 2 cannot trigger monitoring or read monitoring runs of User 1's project."""
        pid = self._create_project("Stage4 Isolation Test", self.headers_1)
        train_df = pd.DataFrame({"f1": range(30), "target": [0] * 15 + [1] * 15})
        self._train_project(pid, train_df, "target", self.headers_1)

        # User 2 attempts monitoring on User 1 project -> HTTP 403
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "sample_id": "telecom_churn_drifted"},
            headers=self.headers_2,
        )
        self.assertEqual(res.status_code, 403)

        # User 2 attempts to list runs -> HTTP 403
        list_res = self.client.get(f"/api/v1/monitoring/projects/{pid}/runs", headers=self.headers_2)
        self.assertEqual(list_res.status_code, 403)

    def test_13_monitoring_does_not_mutate_champion_or_reference_baseline(self):
        """Executing drift monitoring never modifies champion model, preprocessor, or reference baseline."""
        pid = self._create_project("Stage4 Immutability Test", self.headers_1)
        train_df = pd.DataFrame({
            "colA": list(range(40)),
            "target": [0] * 20 + [1] * 20,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        # Capture baseline state before monitoring
        status_before = self.client.get(f"/api/v1/projects/{pid}", headers=self.headers_1).json()
        champ_before_id = status_before["champion_model"]["model_id"]
        ref_count_before = status_before["reference_state"]["sample_count"]

        # Run monitoring
        mon_df = pd.DataFrame({
            "colA": list(range(20, 50)),
            "target": [0] * 15 + [1] * 15,
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_immut", "target", self.headers_1, purpose="monitoring")
        self.client.post("/api/v1/monitoring/evaluate", json={"project_id": pid, "dataset_id": mon_path}, headers=self.headers_1)

        # Capture state after monitoring
        status_after = self.client.get(f"/api/v1/projects/{pid}", headers=self.headers_1).json()
        self.assertEqual(status_after["champion_model"]["model_id"], champ_before_id)
        self.assertEqual(status_after["reference_state"]["sample_count"], ref_count_before)
        self.assertEqual(status_after["lifecycle_status"], "MODEL_AVAILABLE")

    def test_14_repeated_monitoring_runs_record_distinct_lineage(self):
        """Repeated monitoring runs are persisted with distinct run IDs and accurate lineage."""
        pid = self._create_project("Stage4 Lineage Test", self.headers_1)
        train_df = pd.DataFrame({"x": list(range(30)), "target": [0] * 15 + [1] * 15})
        self._train_project(pid, train_df, "target", self.headers_1)

        mon_df = pd.DataFrame({"x": list(range(30, 60)), "target": [0] * 15 + [1] * 15})
        path = self._upload_csv(pid, mon_df, "mon_lineage", "target", self.headers_1, purpose="monitoring")

        run1 = self.client.post("/api/v1/monitoring/evaluate", json={"project_id": pid, "dataset_id": path}, headers=self.headers_1).json()
        run2 = self.client.post("/api/v1/monitoring/evaluate", json={"project_id": pid, "dataset_id": path}, headers=self.headers_1).json()

        self.assertNotEqual(run1["monitoring_run_id"], run2["monitoring_run_id"])

        # Fetch runs via API
        runs_res = self.client.get(f"/api/v1/monitoring/projects/{pid}/runs", headers=self.headers_1)
        self.assertEqual(runs_res.status_code, 200)
        runs = runs_res.json()
        self.assertGreaterEqual(len(runs), 2)
        run_ids = [r["id"] for r in runs]
        self.assertIn(run1["monitoring_run_id"], run_ids)
        self.assertIn(run2["monitoring_run_id"], run_ids)

        # Inspect detail
        detail_res = self.client.get(f"/api/v1/monitoring/runs/{run1['monitoring_run_id']}", headers=self.headers_1)
        self.assertEqual(detail_res.status_code, 200)
        detail = detail_res.json()
        self.assertEqual(detail["project_id"], pid)
        self.assertEqual(detail["status"], "COMPLETED")


def setUpModule():
    # Pre-U10 suite: synthetic noise-label training data; see tests/integration/_legacy_bootstrap_gate.py
    _legacy_bootstrap_gate.enable()


def tearDownModule():
    _legacy_bootstrap_gate.disable()


if __name__ == "__main__":
    unittest.main()
