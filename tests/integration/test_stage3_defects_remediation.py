"""Comprehensive Regression Test Suite for AMDA Stage 3.2:
Defect Remediation Verification for DEF-01, DEF-02, DEF-03, and DEF-04.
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
from amda.integrations.mlflow import mlflow_tracker


class TestStage3DefectsRemediation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.repo = AMDARepository()

        # User 1 (Alpha)
        cls.user_1_id = "remed_user_1_uuid_abc"
        cls.token_1 = create_access_token(
            user_id=cls.user_1_id,
            email="remed_alpha@example.com",
            display_name="Remediation Alpha",
        )
        cls.headers_1 = {"Authorization": f"Bearer {cls.token_1}"}

        # User 2 (Beta)
        cls.user_2_id = "remed_user_2_uuid_xyz"
        cls.token_2 = create_access_token(
            user_id=cls.user_2_id,
            email="remed_beta@example.com",
            display_name="Remediation Beta",
        )
        cls.headers_2 = {"Authorization": f"Bearer {cls.token_2}"}

    def _create_project(self, name: str, headers: dict) -> str:
        res = self.client.post(
            "/api/v1/projects",
            json={"name": name, "description": "Remediation test project"},
            headers=headers,
        )
        self.assertEqual(res.status_code, 201)
        return str(res.json()["id"])

    def _upload_csv(self, project_id: str, df: pd.DataFrame, name: str, target: str, headers: dict) -> str:
        buf = io.BytesIO()
        df.to_csv(buf, index=False)
        buf.seek(0)
        res = self.client.post(
            "/api/v1/datasets/upload",
            data={"project_id": project_id, "name": name, "target_column": target},
            files={"file": (f"{name}.csv", buf, "text/csv")},
            headers=headers,
        )
        self.assertEqual(res.status_code, 201)
        return res.json()["storage_path"]

    # ==========================================================================
    # DEF-01: Database Schema & Reference-State model_id Alignment
    # ==========================================================================

    def test_def01_schema_and_migration_contain_model_id(self):
        """DEF-01: Confirm reference_states migration and schema.sql declare model_id column."""
        mig_path = Path("supabase/migrations/20261025000002_project_lifecycle_and_reference_state.sql")
        schema_path = Path("supabase/schema.sql")

        self.assertTrue(mig_path.exists(), "Migration 20261025000002 does not exist")
        self.assertTrue(schema_path.exists(), "supabase/schema.sql does not exist")

        mig_sql = mig_path.read_text(encoding="utf-8")
        schema_sql = schema_path.read_text(encoding="utf-8")

        # Verify model_id in migration
        self.assertIn("model_id UUID REFERENCES public.models(id)", mig_sql)
        self.assertIn("idx_reference_states_model", mig_sql)
        self.assertIn("ALTER TABLE public.reference_states ADD COLUMN IF NOT EXISTS model_id", mig_sql)

        # Verify model_id in schema.sql
        self.assertIn("CREATE TABLE IF NOT EXISTS public.reference_states", schema_sql)
        self.assertIn("model_id UUID REFERENCES public.models(id)", schema_sql)
        self.assertIn("model_version_id UUID REFERENCES public.model_versions(id)", schema_sql)

    def test_def01_repository_stores_distinct_model_id_and_model_version_id(self):
        """DEF-01: Ensure repository stores distinct model_id and model_version_id in reference_states."""
        pid = self._create_project("DEF01 Repository Test", self.headers_1)
        m_id = "test_model_entity_uuid_123"
        mv_id = "test_model_version_uuid_456"

        rec = self.repo.store_reference_state(
            project_id=pid,
            target_column="churn",
            feature_schema={"features": ["f1", "f2"]},
            summary_stats={"f1": {"mean": 1.0}},
            model_id=m_id,
            model_version_id=mv_id,
            sample_count=45,
        )
        self.assertIsNotNone(rec)
        self.assertEqual(rec["project_id"], pid)
        self.assertEqual(rec["model_id"], m_id)
        self.assertEqual(rec["model_version_id"], mv_id)
        self.assertNotEqual(rec["model_id"], rec["model_version_id"])

        fetched = self.repo.get_reference_state(pid)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched["model_id"], m_id)
        self.assertEqual(fetched["model_version_id"], mv_id)

    # ==========================================================================
    # DEF-02: Target Validation (Reject single-class / constant targets)
    # ==========================================================================

    def test_def02_valid_binary_classification_succeeds(self):
        """DEF-02: Binary classification target with 2 classes succeeds."""
        pid = self._create_project("DEF02 Binary Success", self.headers_1)
        np.random.seed(42)
        df = pd.DataFrame({
            "feature1": np.random.normal(0, 1, 40),
            "feature2": np.random.uniform(0, 10, 40),
            "target": [0] * 20 + [1] * 20,
        })
        storage_path = self._upload_csv(pid, df, "binary_data", "target", self.headers_1)

        res = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={
                "dataset_id": storage_path,
                "target_column": "target",
                "model_type": "decision_tree",
                "project_id": pid,
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "success")

    def test_def02_valid_multiclass_classification_succeeds(self):
        """DEF-02: Multiclass classification target (3 classes) succeeds."""
        pid = self._create_project("DEF02 Multiclass Success", self.headers_1)
        np.random.seed(42)
        df = pd.DataFrame({
            "feature1": np.random.normal(0, 1, 60),
            "feature2": np.random.uniform(0, 10, 60),
            "target": [0] * 20 + [1] * 20 + [2] * 20,
        })
        storage_path = self._upload_csv(pid, df, "multi_data", "target", self.headers_1)

        res = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={
                "dataset_id": storage_path,
                "target_column": "target",
                "model_type": "random_forest",
                "project_id": pid,
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "success")

    def test_def02_constant_single_class_target_rejected(self):
        """DEF-02: Constant single-class target fails with HTTP 400 and creates no valid model/champion."""
        pid = self._create_project("DEF02 Constant Target", self.headers_1)
        df = pd.DataFrame({
            "feature1": list(range(30)),
            "feature2": list(range(30, 60)),
            "target": [1] * 30,  # Only 1 unique class
        })
        storage_path = self._upload_csv(pid, df, "constant_data", "target", self.headers_1)

        res = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={
                "dataset_id": storage_path,
                "target_column": "target",
                "model_type": "random_forest",
                "project_id": pid,
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 400)
        detail = res.json()["detail"]
        self.assertIn("only 1 distinct class", detail)
        self.assertIn("requires at least 2 distinct classes", detail)

        # Confirm no model or reference state was created
        proj = self.client.get(f"/api/v1/projects/{pid}", headers=self.headers_1).json()
        self.assertEqual(proj["lifecycle_status"], "DATASET_REGISTERED")
        self.assertFalse(proj["has_champion"])
        self.assertEqual(len(proj["models"]), 0)
        self.assertIsNone(proj["reference_state"])

    def test_def02_missing_or_all_nan_target_rejected(self):
        """DEF-02: Target column with all NaNs or fewer than 10 non-null values fails with HTTP 400."""
        pid = self._create_project("DEF02 All NaN Target", self.headers_1)
        df = pd.DataFrame({
            "feature1": list(range(20)),
            "target": [None] * 20,
        })
        storage_path = self._upload_csv(pid, df, "nan_data", "target", self.headers_1)

        res = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={
                "dataset_id": storage_path,
                "target_column": "target",
                "model_type": "decision_tree",
                "project_id": pid,
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("labeled rows", res.json()["detail"])

    # ==========================================================================
    # DEF-03: Project-Scoped Model History
    # ==========================================================================

    def test_def03_two_projects_same_user_distinct_history(self):
        """DEF-03: Two projects owned by same user have distinct histories when project_id is passed."""
        pid_a = self._create_project("DEF03 User1 Project A", self.headers_1)
        pid_b = self._create_project("DEF03 User1 Project B", self.headers_1)

        # Train in Project A
        df_a = pd.DataFrame({
            "f1": np.random.normal(0, 1, 40),
            "target": [0] * 20 + [1] * 20,
        })
        path_a = self._upload_csv(pid_a, df_a, "data_a", "target", self.headers_1)
        res_a = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={"dataset_id": path_a, "target_column": "target", "model_type": "decision_tree", "project_id": pid_a},
            headers=self.headers_1,
        )
        self.assertEqual(res_a.status_code, 200)

        # Query history for Project A
        hist_a = self.client.get(f"/api/v1/models/history?project_id={pid_a}", headers=self.headers_1).json()
        self.assertGreaterEqual(len(hist_a), 1)
        for h in hist_a:
            self.assertEqual(h["project_id"], pid_a)

        # Query history for Project B -> must be empty
        hist_b = self.client.get(f"/api/v1/models/history?project_id={pid_b}", headers=self.headers_1).json()
        self.assertEqual(len(hist_b), 0)

    def test_def03_unauthorized_user_cannot_access_project_history(self):
        """DEF-03: User 2 requesting User 1's project model history receives HTTP 403."""
        pid_a = self._create_project("DEF03 Private History A", self.headers_1)
        res = self.client.get(f"/api/v1/models/history?project_id={pid_a}", headers=self.headers_2)
        self.assertEqual(res.status_code, 403)

    # ==========================================================================
    # DEF-04: Accurate Reference Sample Count
    # ==========================================================================

    def test_def04_reference_sample_count_matches_actual_training_rows(self):
        """DEF-04: Stored sample_count equals actual training partition rows, not test_samples * 4."""
        pid = self._create_project("DEF04 Sample Count Accuracy", self.headers_1)
        np.random.seed(99)
        # 50 rows total
        df = pd.DataFrame({
            "col1": np.random.normal(10, 2, 50),
            "col2": np.random.uniform(0, 1, 50),
            "target": [0] * 25 + [1] * 25,
        })
        storage_path = self._upload_csv(pid, df, "sample_count_data", "target", self.headers_1)

        # With test_size=0.2 and val_size=0.1:
        # test_size = 0.2 of 50 = 10 rows
        # val_size = 0.1 of (50 - 10) = 4 rows
        # train_rows = 50 - 10 - 4 = 36 rows
        res = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={
                "dataset_id": storage_path,
                "target_column": "target",
                "model_type": "decision_tree",
                "test_size": 0.2,
                "project_id": pid,
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()

        # Check split log
        split_logs = [l for l in data["tool_execution_logs"] if l["tool_name"] == "transform_and_split_tool"]
        self.assertEqual(len(split_logs), 1)
        actual_train_rows = split_logs[0]["details"]["train_rows"]
        actual_test_rows = split_logs[0]["details"]["test_rows"]
        self.assertEqual(actual_test_rows, 10)
        self.assertEqual(actual_train_rows, 35)

        # Verify reference state sample_count is EXACTLY 35, NOT 10 * 4 = 40!
        ref_res = self.client.get(f"/api/v1/projects/{pid}/reference-state", headers=self.headers_1)
        self.assertEqual(ref_res.status_code, 200)
        ref_data = ref_res.json()
        self.assertEqual(ref_data["sample_count"], actual_train_rows)
        self.assertEqual(ref_data["sample_count"], 35)
        self.assertNotEqual(ref_data["sample_count"], 40)
        self.assertEqual(ref_data["metadata"]["reference_train_samples"], 35)
        self.assertEqual(ref_data["metadata"]["holdout_test_samples"], 10)

    def test_def04_different_test_size_sample_count(self):
        """DEF-04: Test with test_size=0.33 on 60 rows verifies exact training sample count."""
        pid = self._create_project("DEF04 Split 0.33", self.headers_1)
        np.random.seed(123)
        df = pd.DataFrame({
            "col1": np.random.normal(10, 2, 60),
            "target": [0] * 30 + [1] * 30,
        })
        storage_path = self._upload_csv(pid, df, "data_60", "target", self.headers_1)

        res = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={
                "dataset_id": storage_path,
                "target_column": "target",
                "model_type": "decision_tree",
                "test_size": 0.33,
                "project_id": pid,
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200)

        ref_res = self.client.get(f"/api/v1/projects/{pid}/reference-state", headers=self.headers_1)
        ref_data = ref_res.json()

        # 60 rows: test_size=0.33 (~20 rows), val_size=0.1 (~4 rows), train_rows = 36 rows
        self.assertEqual(ref_data["sample_count"], ref_data["metadata"]["reference_train_samples"])
        # If test_samples * 4 was used, it would be 20 * 4 = 80 rows, which exceeds total dataset rows!
        self.assertLessEqual(ref_data["sample_count"], 60)
        self.assertNotEqual(ref_data["sample_count"], 80)


def setUpModule():
    # Pre-U10 suite: synthetic noise-label training data; see tests/integration/_legacy_bootstrap_gate.py
    _legacy_bootstrap_gate.enable()


def tearDownModule():
    _legacy_bootstrap_gate.disable()


if __name__ == "__main__":
    unittest.main()
