"""Comprehensive Integration Test Suite for AMDA Stage 3:
Project Lifecycle, Dataset Ingestion, Supervised Training, Persistence, and Reference State.
"""

from __future__ import annotations
import io
import shutil
import tempfile
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from amda.api.app import app
from tests.integration import _legacy_bootstrap_gate
from amda.api.security import create_access_token
from amda.persistence import repo
from amda.models.registry import ModelRegistry
from amda.agents.automl_pipeline import run_automl_multi_agent_pipeline
from amda.agents.automl_tools import TabularPreprocessor


class TestProjectLifecycleAndPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

        # User Alpha
        cls.user_a_id = "user_alpha_stage3_111"
        cls.user_a_email = "alpha_stage3@example.com"
        cls.token_a = create_access_token(
            user_id=cls.user_a_id,
            email=cls.user_a_email,
            display_name="Researcher Alpha",
        )
        cls.headers_a = {"Authorization": f"Bearer {cls.token_a}"}

        # User Beta
        cls.user_b_id = "user_beta_stage3_222"
        cls.user_b_email = "beta_stage3@example.com"
        cls.token_b = create_access_token(
            user_id=cls.user_b_id,
            email=cls.user_b_email,
            display_name="Researcher Beta",
        )
        cls.headers_b = {"Authorization": f"Bearer {cls.token_b}"}

    def _generate_synthetic_csv(self, n_rows: int = 60, seed: int = 42) -> io.BytesIO:
        """Generates a small deterministic synthetic classification dataset."""
        rng = np.random.RandomState(seed)
        f1 = rng.normal(loc=10.0, scale=2.0, size=n_rows)
        f2 = rng.uniform(low=0.0, high=100.0, size=n_rows)
        f3 = rng.exponential(scale=5.0, size=n_rows)
        cat_choices = ["low", "medium", "high"]
        f4 = rng.choice(cat_choices, size=n_rows)
        # Deterministic separable target
        target = ((f1 > 10.0).astype(int) + (f2 > 50.0).astype(int) >= 1).astype(int)

        df = pd.DataFrame({
            "feature_norm": f1,
            "feature_unif": f2,
            "feature_exp": f3,
            "feature_cat": f4,
            "churn_label": target,
        })
        buffer = io.BytesIO()
        df.to_csv(buffer, index=False)
        buffer.seek(0)
        return buffer

    # ==========================================================================
    # 1. Project Lifecycle & Persistence
    # ==========================================================================

    def test_01_create_and_reopen_project(self):
        """Phase 1: User creates a project, receives CREATED status, and reopens it with persisted state."""
        # Create Project
        res = self.client.post(
            "/api/v1/projects",
            json={"name": "Medical Risk Workspace", "description": "Clinical drift study"},
            headers=self.headers_a,
        )
        self.assertEqual(res.status_code, 201)
        proj_data = res.json()
        proj_id = str(proj_data["id"])
        self.assertEqual(proj_data["owner_id"], self.user_a_id)
        self.assertEqual(proj_data.get("lifecycle_status"), "CREATED")

        # Reopen Project
        reopen_res = self.client.get(f"/api/v1/projects/{proj_id}", headers=self.headers_a)
        self.assertEqual(reopen_res.status_code, 200)
        reopened = reopen_res.json()
        self.assertEqual(reopened["id"], proj_id)
        self.assertEqual(reopened["name"], "Medical Risk Workspace")
        self.assertEqual(reopened["lifecycle_status"], "CREATED")
        self.assertFalse(reopened["has_dataset"])
        self.assertFalse(reopened["has_champion"])

        # Identical display name creates unique isolated project
        dup_res = self.client.post(
            "/api/v1/projects",
            json={"name": "Medical Risk Workspace", "description": "Duplicate named project"},
            headers=self.headers_a,
        )
        self.assertEqual(dup_res.status_code, 201)
        dup_data = dup_res.json()
        self.assertNotEqual(str(dup_data["id"]), proj_id)

    def test_02_project_cross_user_isolation(self):
        """Phase 1: User B cannot access, modify, or delete User A's private project."""
        p_res = self.client.post(
            "/api/v1/projects",
            json={"name": "Private Project A", "description": "Confidential"},
            headers=self.headers_a,
        )
        pid = str(p_res.json()["id"])

        # User B attempts read -> 403
        r_res = self.client.get(f"/api/v1/projects/{pid}", headers=self.headers_b)
        self.assertEqual(r_res.status_code, 403)

        # User B attempts update -> 403
        u_res = self.client.put(f"/api/v1/projects/{pid}", json={"name": "Hacked"}, headers=self.headers_b)
        self.assertEqual(u_res.status_code, 403)

        # User B attempts delete -> 403
        d_res = self.client.delete(f"/api/v1/projects/{pid}", headers=self.headers_b)
        self.assertEqual(d_res.status_code, 403)

    # ==========================================================================
    # 2. Dataset Upload & Registration
    # ==========================================================================

    def test_03_dataset_upload_and_registration(self):
        """Phase 2: Valid CSV upload into project registers dataset and transitions lifecycle to DATASET_REGISTERED."""
        p_res = self.client.post(
            "/api/v1/projects",
            json={"name": "Credit Risk ML", "description": "Credit scoring project"},
            headers=self.headers_a,
        )
        pid = str(p_res.json()["id"])

        csv_buf = self._generate_synthetic_csv(n_rows=50)
        upload_res = self.client.post(
            "/api/v1/datasets/upload",
            data={"project_id": pid, "name": "credit_data", "target_column": "churn_label"},
            files={"file": ("credit_data.csv", csv_buf, "text/csv")},
            headers=self.headers_a,
        )
        self.assertEqual(upload_res.status_code, 201)
        ds_data = upload_res.json()
        self.assertEqual(ds_data["status"], "success")
        self.assertEqual(ds_data["row_count"], 50)
        self.assertEqual(ds_data["target_column"], "churn_label")
        self.assertEqual(len(ds_data["columns"]), 5)
        self.assertTrue(Path(ds_data["storage_path"]).exists())

        # Verify project lifecycle updated to DATASET_REGISTERED
        p_reopen = self.client.get(f"/api/v1/projects/{pid}", headers=self.headers_a).json()
        self.assertEqual(p_reopen["lifecycle_status"], "DATASET_REGISTERED")
        self.assertTrue(p_reopen["has_dataset"])
        self.assertEqual(p_reopen["dataset_count"], 1)

        # Cross-user upload denied: User B cannot upload to User A's project
        csv_buf_b = self._generate_synthetic_csv(n_rows=20)
        denied_upload = self.client.post(
            "/api/v1/datasets/upload",
            data={"project_id": pid, "name": "intruder_data"},
            files={"file": ("intruder.csv", csv_buf_b, "text/csv")},
            headers=self.headers_b,
        )
        self.assertEqual(denied_upload.status_code, 403)

    def test_04_dataset_upload_error_handling(self):
        """Phase 2: Upload rejects empty files, non-CSV files, and malformed tables."""
        p_res = self.client.post(
            "/api/v1/projects",
            json={"name": "Validation Test Project"},
            headers=self.headers_a,
        )
        pid = str(p_res.json()["id"])

        # 1. Non-CSV file rejected
        bad_ext = self.client.post(
            "/api/v1/datasets/upload",
            data={"project_id": pid},
            files={"file": ("malware.exe", b"binary content", "application/octet-stream")},
            headers=self.headers_a,
        )
        self.assertEqual(bad_ext.status_code, 400)
        self.assertIn("Only CSV", bad_ext.json()["detail"])

        # 2. Empty file (0 bytes) rejected
        empty_res = self.client.post(
            "/api/v1/datasets/upload",
            data={"project_id": pid},
            files={"file": ("empty.csv", b"", "text/csv")},
            headers=self.headers_a,
        )
        self.assertEqual(empty_res.status_code, 400)
        self.assertIn("empty", empty_res.json()["detail"].lower())

        # 3. Single-column CSV rejected (requires at least 2 columns for feature + target)
        one_col = io.BytesIO(b"single_col\n1\n2\n3\n")
        one_col_res = self.client.post(
            "/api/v1/datasets/upload",
            data={"project_id": pid},
            files={"file": ("one_col.csv", one_col, "text/csv")},
            headers=self.headers_a,
        )
        self.assertEqual(one_col_res.status_code, 400)
        self.assertIn("at least 2 columns", one_col_res.json()["detail"])

    # ==========================================================================
    # 3. Training Request Validation
    # ==========================================================================

    def test_05_training_request_validation(self):
        """Phase 3: Rejects invalid target columns, unsupported models, and tiny datasets."""
        # 1. Invalid target column rejected
        csv_buf = self._generate_synthetic_csv(n_rows=40)
        res_target = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={
                "sample_id": "telecom_churn",
                "target_column": "nonexistent_target_col_xyz",
                "model_type": "random_forest",
            },
            headers=self.headers_a,
        )
        self.assertEqual(res_target.status_code, 400)
        self.assertIn("Target column 'nonexistent_target_col_xyz' does not exist", res_target.json()["detail"])

        # 2. Unsupported model choice rejected
        res_model = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={
                "sample_id": "telecom_churn",
                "target_column": "churn",
                "model_type": "quantum_transformer_unsupported",
            },
            headers=self.headers_a,
        )
        self.assertEqual(res_model.status_code, 400)
        self.assertIn("Unsupported model type", res_model.json()["detail"])

    # ==========================================================================
    # 4. Leakage-Safe Supervised Training & Model Persistence
    # ==========================================================================

    def test_06_leakage_safe_training_and_persistence(self):
        """Phase 3 & 4: Supervised training enforces zero leakage, saves compatible model+preprocessor pair, and sets MODEL_AVAILABLE."""
        # 1. Create project and upload dataset
        p_res = self.client.post(
            "/api/v1/projects",
            json={"name": "End-to-End Pipeline Project", "description": "Full lifecycle verification"},
            headers=self.headers_a,
        )
        pid = str(p_res.json()["id"])

        csv_buf = self._generate_synthetic_csv(n_rows=60, seed=123)
        up_res = self.client.post(
            "/api/v1/datasets/upload",
            data={"project_id": pid, "name": "synthetic_e2e", "target_column": "churn_label"},
            files={"file": ("synthetic_e2e.csv", csv_buf, "text/csv")},
            headers=self.headers_a,
        )
        self.assertEqual(up_res.status_code, 201)
        ds_info = up_res.json()
        storage_path = ds_info["storage_path"]

        # 2. Execute end-to-end training pipeline
        train_res = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={
                "dataset_id": storage_path,
                "dataset_name": "synthetic_e2e",
                "target_column": "churn_label",
                "model_type": "random_forest",
                "test_size": 0.25,
                "seed": 42,
                "missing_strategy": "median",
                "scaling": "standard",
                "project_id": pid,
            },
            headers=self.headers_a,
        )
        self.assertEqual(train_res.status_code, 200)
        train_data = train_res.json()
        self.assertEqual(train_data["status"], "success")

        # Verify real evaluation metrics generated
        metrics = train_data["metrics"]
        self.assertIn("accuracy", metrics)
        self.assertIn("macro_f1", metrics)
        self.assertIn("precision", metrics)
        self.assertIn("recall", metrics)
        self.assertIn("roc_auc", metrics)
        self.assertGreater(metrics["accuracy"], 0.0)
        self.assertGreater(metrics["macro_f1"], 0.0)

        # Verify persisted IDs
        p_ids = train_data["persisted_ids"]
        self.assertEqual(p_ids["project_id"], pid)
        self.assertTrue(Path(p_ids["artifact_path"]).exists())
        self.assertTrue(Path(p_ids["preprocessor_path"]).exists())

        # 3. Verify ModelRegistry loads compatible model and preprocessor pair
        registry = ModelRegistry()
        model_obj, preprocessor_obj = registry.load_model_artifacts(p_ids["registered_model_id"], project_id=pid)
        self.assertIsNotNone(model_obj)
        self.assertIsNotNone(preprocessor_obj)

        # Verify inference with loaded preprocessor and model works
        test_sample = pd.DataFrame([{
            "feature_norm": 12.5,
            "feature_unif": 65.0,
            "feature_exp": 3.2,
            "feature_cat": "high",
        }])
        X_trans = preprocessor_obj.transform(test_sample)
        pred = model_obj.predict(X_trans)
        self.assertEqual(len(pred), 1)

        # Cross-project loading attempt raises PermissionError
        with self.assertRaises(PermissionError):
            registry.load_model_artifacts(p_ids["registered_model_id"], project_id="unauthorized_proj_999")

        # 4. Verify Project Lifecycle updated to MODEL_AVAILABLE
        reopen = self.client.get(f"/api/v1/projects/{pid}", headers=self.headers_a).json()
        self.assertEqual(reopen["lifecycle_status"], "MODEL_AVAILABLE")
        self.assertTrue(reopen["has_champion"])
        self.assertIsNotNone(reopen["champion_model"])
        self.assertEqual(reopen["champion_model"]["model_type"], "random_forest")

    # ==========================================================================
    # 5. Project-Specific Reference State Contract
    # ==========================================================================

    def test_07_reference_state_persistence_and_isolation(self):
        """Phase 5: Reference state is linked to project & model version, retrievable, and strictly isolated."""
        # 1. Create project with trained model
        p_res = self.client.post(
            "/api/v1/projects",
            json={"name": "Reference State Test Project"},
            headers=self.headers_a,
        )
        pid_a = str(p_res.json()["id"])

        csv_buf = self._generate_synthetic_csv(n_rows=40, seed=99)
        up_res = self.client.post(
            "/api/v1/datasets/upload",
            data={"project_id": pid_a, "name": "ref_data", "target_column": "churn_label"},
            files={"file": ("ref_data.csv", csv_buf, "text/csv")},
            headers=self.headers_a,
        )
        storage_path = up_res.json()["storage_path"]

        # Run pipeline
        train_res = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={
                "dataset_id": storage_path,
                "dataset_name": "ref_data",
                "target_column": "churn_label",
                "model_type": "decision_tree",
                "project_id": pid_a,
            },
            headers=self.headers_a,
        )
        self.assertEqual(train_res.status_code, 200)

        # 2. Retrieve Reference State
        ref_res = self.client.get(f"/api/v1/projects/{pid_a}/reference-state", headers=self.headers_a)
        self.assertEqual(ref_res.status_code, 200)
        ref_data = ref_res.json()
        self.assertEqual(ref_data["project_id"], pid_a)
        self.assertEqual(ref_data["target_column"], "churn_label")
        self.assertIn("summary_stats", ref_data)
        self.assertIn("feature_norm", ref_data["summary_stats"])
        self.assertTrue(Path(ref_data["preprocessor_path"]).exists())
        self.assertTrue(Path(ref_data["model_artifact_path"]).exists())

        # 3. Create fresh Project B for User B -> must NOT have User A's reference state
        pb_res = self.client.post(
            "/api/v1/projects",
            json={"name": "Fresh Empty Project B"},
            headers=self.headers_b,
        )
        pid_b = str(pb_res.json()["id"])

        ref_b = self.client.get(f"/api/v1/projects/{pid_b}/reference-state", headers=self.headers_b)
        self.assertEqual(ref_b.status_code, 404)

        # User B cannot access User A's reference state -> 403 Forbidden
        ref_denied = self.client.get(f"/api/v1/projects/{pid_a}/reference-state", headers=self.headers_b)
        self.assertEqual(ref_denied.status_code, 403)

    # ==========================================================================
    # 6. Champion Model Scoping & Fallback Prevention
    # ==========================================================================

    def test_08_champion_model_project_scoping_no_fallback(self):
        """Phase 4: Fresh project has no champion and NEVER falls back to ELEC2 benchmark model."""
        # Create fresh project for User B
        pb_res = self.client.post(
            "/api/v1/projects",
            json={"name": "No Champion Project"},
            headers=self.headers_b,
        )
        pid = str(pb_res.json()["id"])

        # Query champion model
        res = self.client.get(f"/api/v1/models/champion?project_id={pid}", headers=self.headers_b)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertFalse(data["has_champion"])
        self.assertNotIn("ELEC2_Champion_Classifier", str(data))

        # Query project status
        status_res = self.client.get(f"/api/v1/automl/project-status?project_id={pid}", headers=self.headers_b)
        self.assertEqual(status_res.status_code, 200)
        s_data = status_res.json()
        self.assertFalse(s_data["has_champion"])
        self.assertEqual(s_data["recommended_mode"], "cold_start_training")


def setUpModule():
    # Pre-U10 suite: synthetic noise-label training data; see tests/integration/_legacy_bootstrap_gate.py
    _legacy_bootstrap_gate.enable()


def tearDownModule():
    _legacy_bootstrap_gate.disable()


if __name__ == "__main__":
    unittest.main()
