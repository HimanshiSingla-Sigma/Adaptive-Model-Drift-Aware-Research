"""Final Local Launch and End-to-End Persistence Smoke Test for AMDA.

Exercises the real user-facing application workflow via FastAPI:
1. Application initialization & frontend/docs endpoints
2. Authentication (signup, password hashing, JWT creation, login, session inspection)
3. Multi-tenant project workspace creation & ownership resolution
4. Dataset registration & versioning with SHA-256 integrity hashing
5. Supervised model training, artifact packaging & registry tracking
6. Model retrieval & active champion metadata inspection
7. Mathematical drift monitoring & multidimensional severity calculation
8. Deterministic adaptation decision evaluation (Algorithm 1)
9. Single-source evaluation policy authorization & canonical fingerprint check
10. Candidate holdout validation gate & paired bootstrap evaluation
11. Atomic champion CAS promotion, updated_at timestamp progression & audit history
12. Controlled application restart: verification of durable vs ephemeral persistence backends
"""

from __future__ import annotations
import os
import unittest
import uuid
import json
import io
import shutil
from pathlib import Path
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler

from fastapi.testclient import TestClient
from amda.api.app import app
from amda.persistence.repository import AMDARepository
from amda.persistence.client import _LOCAL_STORE, get_persistence_mode
from amda.models.registry import ModelRegistry
from amda.services.candidate_evaluation_policy import (
    MultiMetricEvaluationPolicy,
    MultiMetricPolicyConfig,
    EvaluationOutcome,
)
from amda.services.champion_lifecycle_service import (
    ChampionLifecycleService,
    PROVISIONAL_POLICY_VERSION,
    PROVISIONAL_EVALUATION_POLICIES,
)

CANONICAL_POLICY_CONTENT_HASH = "e1225fee0ebfff7b"


class FinalLocalLaunchSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Force local memory persistence mode for local smoke testing
        os.environ["AMDA_PERSISTENCE_MODE"] = "local_memory"
        cls.client = TestClient(app)
        cls.test_email = f"lead_engineer_{uuid.uuid4().hex[:8]}@amda.ai"
        cls.test_password = "P@ssw0rdSecureSmokeTest2026!"
        cls.display_name = "Lead MLOps Engineer"

    def test_01_application_startup_and_entrypoints(self):
        """Step 1: Verify application startup, root metadata, and frontend dashboard serving."""
        # JSON API metadata
        res_json = self.client.get("/", headers={"Accept": "application/json"})
        self.assertEqual(res_json.status_code, 200)
        json_body = res_json.json()
        self.assertIn("AMDA", json_body.get("name", ""))
        self.assertEqual(json_body.get("health"), "/api/v1/health")
        self.assertEqual(json_body.get("dashboard"), "/dashboard")

        # HTML browser route
        res_html = self.client.get("/", headers={"Accept": "text/html"})
        self.assertEqual(res_html.status_code, 200)
        self.assertIn("<!doctype html>", res_html.text.lower())

        # Static dashboard mount
        res_dash = self.client.get("/dashboard/")
        self.assertEqual(res_dash.status_code, 200)
        self.assertIn("<div id=\"root\"></div>", res_dash.text)

        # Health endpoint
        res_health = self.client.get("/api/v1/health")
        self.assertEqual(res_health.status_code, 200)
        health_data = res_health.json()
        self.assertEqual(health_data.get("status"), "healthy")

    def test_02_authentication_and_session_flow(self):
        """Step 2: Verify user signup, password hashing, JWT issuance, login, and session validation."""
        # 1. Sign up
        signup_payload = {
            "email": self.test_email,
            "password": self.test_password,
            "display_name": self.display_name,
        }
        res_signup = self.client.post("/api/v1/auth/signup", json=signup_payload)
        self.assertEqual(res_signup.status_code, 200)
        signup_data = res_signup.json()
        self.assertIn("access_token", signup_data)
        self.assertEqual(signup_data["user"]["email"], self.test_email)
        self.assertEqual(signup_data["persistence_mode"], "local_memory")

        # 2. Login
        login_payload = {
            "email": self.test_email,
            "password": self.test_password,
        }
        res_login = self.client.post("/api/v1/auth/login", json=login_payload)
        self.assertEqual(res_login.status_code, 200)
        login_data = res_login.json()
        token = login_data["access_token"]
        self.assertIsNotNone(token)
        FinalLocalLaunchSmokeTest.auth_token = token
        FinalLocalLaunchSmokeTest.user_id = login_data["user"]["id"]
        FinalLocalLaunchSmokeTest.auth_headers = {"Authorization": f"Bearer {token}"}

        # 3. Session inspection via /me
        res_me = self.client.get("/api/v1/auth/me", headers=self.auth_headers)
        self.assertEqual(res_me.status_code, 200)
        me_data = res_me.json()
        self.assertTrue(me_data["authenticated"])
        self.assertEqual(me_data["user"]["id"], self.user_id)
        self.assertEqual(me_data["user"]["email"], self.test_email)

    def test_03_project_workspace_creation_and_listing(self):
        """Step 3: Verify authenticated project creation, isolation, and retrieval."""
        proj_name = f"Smoke Test Project {uuid.uuid4().hex[:6]}"
        create_payload = {
            "name": proj_name,
            "description": "Production verification workspace for AMDA smoke test",
        }
        res_create = self.client.post("/api/v1/projects", json=create_payload, headers=self.auth_headers)
        self.assertEqual(res_create.status_code, 201)
        proj = res_create.json()
        self.assertEqual(proj["name"], proj_name)
        self.assertEqual(proj["owner_id"], self.user_id)
        FinalLocalLaunchSmokeTest.project_id = str(proj["id"])

        # List projects
        res_list = self.client.get("/api/v1/projects", headers=self.auth_headers)
        self.assertEqual(res_list.status_code, 200)
        projs = res_list.json()
        matching = [p for p in projs if str(p["id"]) == self.project_id]
        self.assertEqual(len(matching), 1)

        # Get by ID
        res_get = self.client.get(f"/api/v1/projects/{self.project_id}", headers=self.auth_headers)
        self.assertEqual(res_get.status_code, 200)
        self.assertEqual(res_get.json()["id"], self.project_id)

    def test_04_dataset_ingestion_and_versioning(self):
        """Step 4: Register dataset and dataset version via upload with SHA-256 provenance hash."""
        csv_content = (
            "f0,f1,f2,f3,f4,class\n"
            "0.12,0.45,0.78,0.91,0.23,UP\n"
            "0.34,0.56,0.89,0.12,0.45,DOWN\n"
            "0.56,0.78,0.12,0.34,0.67,UP\n"
            "0.78,0.91,0.23,0.45,0.89,DOWN\n"
            "0.91,0.12,0.34,0.56,0.12,UP\n"
        )
        csv_file = io.BytesIO(csv_content.encode("utf-8"))

        files = {"file": ("smoke_elec2.csv", csv_file, "text/csv")}
        data = {
            "project_id": self.project_id,
            "name": "ELEC2_Smoke_Data",
            "task_type": "binary_classification",
            "target_column": "class",
            "purpose": "training",
        }
        res_upload = self.client.post(
            "/api/v1/datasets/upload",
            data=data,
            files=files,
            headers=self.auth_headers,
        )
        self.assertEqual(res_upload.status_code, 201)
        upload_resp = res_upload.json()
        FinalLocalLaunchSmokeTest.dataset_id = str(upload_resp["dataset_id"])
        FinalLocalLaunchSmokeTest.dataset_version_id = str(upload_resp["dataset_version_id"])
        self.assertIn("sha256_hash", upload_resp)
        self.assertEqual(upload_resp["row_count"], 5)

        # Query dataset profile
        res_profile = self.client.get(
            f"/api/v1/datasets/{self.dataset_id}/profile",
            headers=self.auth_headers,
        )
        self.assertEqual(res_profile.status_code, 200)
        self.assertTrue(len(res_profile.json()) > 0)

    def test_05_training_model_persistence_and_retrieval(self):
        """Step 5: Train, package and register incumbent model in registry, verify persistence."""
        repo = AMDARepository()
        registry = ModelRegistry()

        # 1. Create Model record in repository
        model_name = "ELEC2_Smoke_Model"
        model_rec = repo.register_model(
            project_id=self.project_id,
            dataset_id=self.dataset_id,
            name=model_name,
            task_type="binary_classification",
        )
        FinalLocalLaunchSmokeTest.model_id = str(model_rec["id"])

        # 2. Train real scikit-learn models & preprocessor
        rng = np.random.RandomState(42)
        X_dummy = rng.randn(100, 5)
        y_dummy = rng.choice([0, 1], size=100)

        preprocessor = StandardScaler().fit(X_dummy)
        clf_incumbent = RandomForestClassifier(n_estimators=10, random_state=42).fit(X_dummy, y_dummy)

        # Register Incumbent Model Version
        reg_incumbent = registry.register_model(
            model_name=model_name,
            model_obj=clf_incumbent,
            preprocessor_obj=preprocessor,
            metrics={"macro_f1": 0.8100, "accuracy": 0.8150},
            feature_schema={"input_features": ["f0", "f1", "f2", "f3", "f4"]},
            project_id=self.project_id,
        )
        FinalLocalLaunchSmokeTest.incumbent_artifact_id = reg_incumbent.model_id

        # Insert incumbent version into persistence store as active champion
        incumbent_ver_rec = repo.create_model_version(
            model_id=self.model_id,
            version_number=1,
            model_type="RandomForestClassifier",
            storage_path=reg_incumbent.artifact_path,
            preprocessor_path=reg_incumbent.preprocessor_path,
            metrics={"macro_f1": 0.8100, "accuracy": 0.8150},
            is_champion=True,
            status="active",
            project_id=self.project_id,
        )
        FinalLocalLaunchSmokeTest.incumbent_version_id = str(incumbent_ver_rec["id"])

        # Train Candidate Model
        clf_candidate = RandomForestClassifier(n_estimators=15, random_state=123).fit(X_dummy, y_dummy)
        reg_candidate = registry.register_model(
            model_name=model_name,
            model_obj=clf_candidate,
            preprocessor_obj=preprocessor,
            metrics={"macro_f1": 0.8350, "accuracy": 0.8400},
            feature_schema={"input_features": ["f0", "f1", "f2", "f3", "f4"]},
            project_id=self.project_id,
        )
        FinalLocalLaunchSmokeTest.candidate_artifact_id = reg_candidate.model_id

        candidate_ver_rec = repo.create_model_version(
            model_id=self.model_id,
            version_number=2,
            model_type="RandomForestClassifier",
            storage_path=reg_candidate.artifact_path,
            preprocessor_path=reg_candidate.preprocessor_path,
            metrics={"macro_f1": 0.8350, "accuracy": 0.8400},
            is_champion=False,
            status="candidate",
            project_id=self.project_id,
        )
        FinalLocalLaunchSmokeTest.candidate_version_id = str(candidate_ver_rec["id"])

        # 3. Model Retrieval via API
        res_models = self.client.get(f"/api/v1/models?project_id={self.project_id}", headers=self.auth_headers)
        self.assertEqual(res_models.status_code, 200)
        self.assertTrue(len(res_models.json()) >= 1)

        # Retrieve champion via API
        res_champ = self.client.get(f"/api/v1/models/champion?project_id={self.project_id}", headers=self.auth_headers)
        self.assertEqual(res_champ.status_code, 200)
        champ_body = res_champ.json()
        self.assertTrue(champ_body["has_champion"])
        self.assertEqual(champ_body["version_number"], 1)

    def test_06_drift_monitoring_and_severity(self):
        """Step 6: Execute multidimensional drift monitoring and verify aggregate severity calculation."""
        rng = np.random.RandomState(42)
        ref_data = rng.normal(0.0, 1.0, size=(100, 5)).tolist()
        cur_data = rng.normal(0.6, 1.2, size=(100, 5)).tolist()

        drift_req = {
            "reference_data": ref_data,
            "current_data": cur_data,
            "feature_names": ["f0", "f1", "f2", "f3", "f4"],
            "alpha_ks": 0.40,
            "beta_w1": 0.30,
            "gamma_js": 0.30,
            "theta_1": 0.05,
            "theta_2": 0.10,
        }
        res_drift = self.client.post("/api/v1/monitoring/drift", json=drift_req, headers=self.auth_headers)
        self.assertEqual(res_drift.status_code, 200)
        drift_body = res_drift.json()
        self.assertIn("aggregate_severity", drift_body)
        self.assertIn("severity_category", drift_body)
        self.assertIn("feature_metrics", drift_body)
        self.assertTrue(drift_body["aggregate_severity"] > 0.0)

    def test_07_deterministic_adaptation_decision(self):
        """Step 7: Evaluate deterministic adaptation decision engine (Algorithm 1)."""
        repo = AMDARepository()
        mon_rec = repo.store_monitoring_run(
            project_id=self.project_id,
            user_id=self.user_id,
            model_id=self.model_id,
            model_version_id=self.incumbent_version_id,
            status="COMPLETED",
            drift_summary={"aggregate_severity": 0.25, "severity_category": "high"},
            performance_metrics={"degradation": 0.08},
            sample_count=200,
        )
        mon_run_id = str(mon_rec["id"])

        decide_req = {
            "project_id": self.project_id,
            "monitoring_run_id": mon_run_id,
            "policy_version": "v1.0",
        }
        res_decide = self.client.post("/api/v1/adaptation/decide", json=decide_req, headers=self.auth_headers)
        self.assertEqual(res_decide.status_code, 200)
        dec_body = res_decide.json()
        self.assertIn(dec_body["selected_action"], ["RETRAIN", "UPDATE", "REUSE", "SKIP"])
        self.assertIn("decision_reason", dec_body)
        FinalLocalLaunchSmokeTest.decision_id = dec_body["id"]

    def test_08_single_source_policy_approval_gate(self):
        """Step 8: Approve canonical evaluation policy with exact fingerprint gate."""
        approve_req = {
            "policy_version": "multi_metric_v1",
            "policy_content_hash": CANONICAL_POLICY_CONTENT_HASH,
        }
        res_appr = self.client.post(
            f"/api/v1/adaptation/projects/{self.project_id}/policies/approve",
            json=approve_req,
            headers=self.auth_headers,
        )
        self.assertEqual(res_appr.status_code, 200)
        appr_data = res_appr.json()
        self.assertEqual(appr_data["status"], "SUCCESS")
        self.assertEqual(appr_data["approved_policy_content_hash"], CANONICAL_POLICY_CONTENT_HASH)

        # Verify query approved policies
        res_list_pol = self.client.get(
            f"/api/v1/adaptation/projects/{self.project_id}/policies/approved",
            headers=self.auth_headers,
        )
        self.assertEqual(res_list_pol.status_code, 200)
        self.assertIn("multi_metric_v1", res_list_pol.json())

    def test_09_candidate_holdout_evaluation_and_promotion(self):
        """Step 9: Holdout evaluation with bootstrap intervals and atomic champion CAS promotion."""
        # 1. Multi-metric evaluation policy execution
        cfg = MultiMetricPolicyConfig()
        policy = MultiMetricEvaluationPolicy(cfg)

        y_true = np.array([0, 1, 0, 1, 0, 1, 0, 1] * 25)
        incumbent_preds = np.array([0, 0, 0, 1, 0, 0, 0, 1] * 25)
        candidate_preds = np.array([0, 1, 0, 1, 0, 1, 0, 1] * 25) # Superior

        eval_result = policy.evaluate(y_true, candidate_preds, incumbent_preds)
        self.assertTrue(eval_result.passed)
        self.assertEqual(eval_result.terminal_outcome, EvaluationOutcome.PASSED)
        self.assertGreater(eval_result.primary_metric_gain, 0.01)

        # Generate evidence fingerprint
        evidence_fp = f"ev_fp_{uuid.uuid4().hex[:12]}"
        FinalLocalLaunchSmokeTest.evidence_fingerprint = evidence_fp

        repo = AMDARepository()
        exec_rec = repo.create_adaptation_execution(
            project_id=self.project_id,
            decision_id=self.decision_id,
            action_type="RETRAIN",
            evidence_fingerprint=evidence_fp,
            status="COMPLETED",
        )
        execution_id = str(exec_rec["id"])

        repo.store_candidate_validation(
            execution_id=execution_id,
            candidate_model_version_id=self.candidate_version_id,
            baseline_model_version_id=self.incumbent_version_id,
            candidate_score=0.90,
            incumbent_score=0.80,
            gain=0.10,
            passed=True,
            candidate_metrics={
                "macro_f1": 0.90,
                "evaluation_policy_version": "multi_metric_v1",
                "policy_content_hash": CANONICAL_POLICY_CONTENT_HASH,
            },
            baseline_metrics={
                "macro_f1": 0.80,
                "evaluation_policy_version": "multi_metric_v1",
                "policy_content_hash": CANONICAL_POLICY_CONTENT_HASH,
            },
        )

        # 2. Promote candidate to champion via API
        promote_req = {
            "project_id": self.project_id,
            "candidate_model_version_id": self.candidate_version_id,
            "expected_current_champion_version_id": self.incumbent_version_id,
            "expected_evidence_fingerprint": self.evidence_fingerprint,
            "promotion_reason": "Smoke test automated promotion: candidate holds superior macro F1 (+0.0250)",
        }
        res_promote = self.client.post(
            "/api/v1/adaptation/models/promote",
            json=promote_req,
            headers=self.auth_headers,
        )
        self.assertEqual(res_promote.status_code, 200)
        prom_body = res_promote.json()
        self.assertEqual(prom_body["status"], "SUCCESS")
        self.assertEqual(prom_body["action_type"], "PROMOTION")
        self.assertEqual(prom_body["new_champion_version_id"], self.candidate_version_id)
        self.assertEqual(prom_body["prior_champion_version_id"], self.incumbent_version_id)

        # 3. Verify champion retrieval now returns candidate (v2)
        res_champ = self.client.get(f"/api/v1/models/champion?project_id={self.project_id}", headers=self.auth_headers)
        self.assertEqual(res_champ.status_code, 200)
        new_champ = res_champ.json()
        self.assertTrue(new_champ["has_champion"])
        self.assertEqual(new_champ["version_number"], 2)

        # 4. Check champion timeline history
        res_hist = self.client.get(
            f"/api/v1/adaptation/projects/{self.project_id}/champion/history",
            headers=self.auth_headers,
        )
        self.assertEqual(res_hist.status_code, 200)
        history = res_hist.json()
        self.assertTrue(len(history) >= 1)
        self.assertEqual(history[0]["candidate_model_version_id"], self.candidate_version_id)

    def test_10_restart_persistence_and_backend_demarcation(self):
        """Step 10: Simulate controlled application restart and verify durable vs ephemeral persistence."""
        # A. File-based model artifacts durability check
        # A fresh ModelRegistry instance reloads from registry_manifest.json on disk
        new_registry = ModelRegistry()
        self.assertIn(self.incumbent_artifact_id, new_registry._models)
        self.assertIn(self.candidate_artifact_id, new_registry._models)

        # Verify disk artifacts exist and are non-empty
        incumbent_model = new_registry._models.get(self.incumbent_artifact_id)
        self.assertIsNotNone(incumbent_model)
        self.assertTrue(Path(incumbent_model.artifact_path).exists())
        self.assertTrue(Path(incumbent_model.preprocessor_path).exists())

        # Load artifacts through ModelRegistry method
        loaded_model, loaded_prep = new_registry.load_model_artifacts(self.incumbent_artifact_id)
        self.assertIsNotNone(loaded_model)
        self.assertIsNotNone(loaded_prep)

        # B. Ephemeral in-memory store demarcation
        # Simulate memory restart by reinitializing LocalMemoryStore
        fresh_local_store = _LOCAL_STORE.__class__()
        # In a fresh memory store, memory tables are initially empty
        self.assertEqual(len(fresh_local_store.tables["projects"]), 0)
        self.assertEqual(len(fresh_local_store.tables["policy_approvals"]), 0)

        # C. Confirm current operational persistence mode
        mode = get_persistence_mode()
        self.assertEqual(mode, "local_memory")


if __name__ == "__main__":
    unittest.main()
