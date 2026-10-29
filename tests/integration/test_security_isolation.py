"""Comprehensive Integration Test Suite for Multi-User Authentication, Server-Side Project Ownership, and Data Isolation."""

import unittest
import sys
from pathlib import Path
from datetime import timedelta
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.api.app import app, get_cors_origins
from amda.api.security import (
    create_access_token,
    hash_password,
    verify_password,
    verify_project_ownership,
    get_jwt_secret,
    resolve_secure_dataset_path,
    AuthUser,
)
from amda.persistence import repo
from amda.integrations.mlflow import mlflow_tracker


class TestSecurityAndDataIsolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

        # Create two distinct test users
        cls.user_a_id = "user_a_id_111"
        cls.user_a_email = "user_a@example.com"
        cls.token_a = create_access_token(
            user_id=cls.user_a_id,
            email=cls.user_a_email,
            display_name="UserAlpha",
        )
        cls.headers_a = {"Authorization": f"Bearer {cls.token_a}"}

        cls.user_b_id = "user_b_id_222"
        cls.user_b_email = "user_b@example.com"
        cls.token_b = create_access_token(
            user_id=cls.user_b_id,
            email=cls.user_b_email,
            display_name="UserBeta",
        )
        cls.headers_b = {"Authorization": f"Bearer {cls.token_b}"}

        # Seed Project A for User A
        cls.project_a = repo.create_project(
            name="Project Alpha Private",
            description="Confidential project for User A",
            owner_id=cls.user_a_id,
        )
        cls.proj_a_id = str(cls.project_a["id"])

        # Seed Project B for User B
        cls.project_b = repo.create_project(
            name="Project Beta Private",
            description="Confidential project for User B",
            owner_id=cls.user_b_id,
        )
        cls.proj_b_id = str(cls.project_b["id"])

    # --------------------------------------------------------------------------
    # Authentication Tests (Cases 1-5)
    # --------------------------------------------------------------------------

    def test_01_protected_endpoint_no_token(self):
        """Case 1: Protected endpoint without Authorization header must return 401."""
        res = self.client.get("/api/v1/projects")
        self.assertEqual(res.status_code, 401)
        self.assertIn("Authentication required", res.json()["detail"])

    def test_02_invalid_or_malformed_token(self):
        """Case 2: Invalid or malformed token must return 401."""
        res = self.client.get("/api/v1/projects", headers={"Authorization": "Bearer malformed.invalid.token"})
        self.assertEqual(res.status_code, 401)
        self.assertIn("Invalid authentication token", res.json()["detail"])

    def test_03_expired_token(self):
        """Case 3: Expired token must return 401."""
        expired_token = create_access_token(
            user_id="expired_user",
            email="expired@example.com",
            display_name="Expired",
            expires_delta=timedelta(seconds=-3600),
        )
        res = self.client.get("/api/v1/projects", headers={"Authorization": f"Bearer {expired_token}"})
        self.assertEqual(res.status_code, 401)
        self.assertIn("expired", res.json()["detail"].lower())

    def test_04_valid_authenticated_user(self):
        """Case 4: Valid authenticated token resolves server-side identity via /auth/me."""
        res = self.client.get("/api/v1/auth/me", headers=self.headers_a)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["authenticated"])
        self.assertEqual(data["user"]["id"], self.user_a_id)
        self.assertEqual(data["user"]["email"], self.user_a_email)

    def test_05_client_supplied_user_id_conflict_ignored(self):
        """Case 5: Server strictly overrides client-supplied user_id with verified token identity."""
        # User A sends request attempting to claim user_b_id
        res = self.client.post(
            "/api/v1/automl/run-pipeline",
            headers=self.headers_a,
            json={
                "sample_id": "telecom_churn",
                "target_column": "churn",
                "user_id": self.user_b_id, # Spoof attempt
                "project_name": "Alpha Verified Workspace",
            },
        )
        self.assertEqual(res.status_code, 200)
        # Verify in repository that project was created with owner_id = user_a_id, not user_b_id
        matching_projs = repo.select("projects", filters={"name": "Alpha Verified Workspace"})
        self.assertTrue(len(matching_projs) > 0)
        self.assertEqual(matching_projs[0]["owner_id"], self.user_a_id)

    # --------------------------------------------------------------------------
    # Project Ownership & Access Isolation Tests (Cases 6-15)
    # --------------------------------------------------------------------------

    def test_06_user_a_can_list_and_retrieve_own_project(self):
        """Case 6: User A can list and retrieve their own project."""
        # List
        list_res = self.client.get("/api/v1/projects", headers=self.headers_a)
        self.assertEqual(list_res.status_code, 200)
        projs = list_res.json()
        self.assertTrue(any(p["id"] == self.proj_a_id for p in projs))

        # Retrieve
        get_res = self.client.get(f"/api/v1/projects/{self.proj_a_id}", headers=self.headers_a)
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.json()["name"], "Project Alpha Private")

    def test_07_user_b_cannot_list_user_a_private_project(self):
        """Case 7: User B's project listing must not include User A's private project."""
        res = self.client.get("/api/v1/projects", headers=self.headers_b)
        self.assertEqual(res.status_code, 200)
        projs = res.json()
        self.assertTrue(any(p["id"] == self.proj_b_id for p in projs))
        self.assertFalse(any(p["id"] == self.proj_a_id for p in projs))

    def test_08_user_b_cannot_retrieve_update_or_delete_user_a_project(self):
        """Case 8: User B must receive 403 Forbidden when attempting to get, update, or delete Project A."""
        # 1. GET
        get_res = self.client.get(f"/api/v1/projects/{self.proj_a_id}", headers=self.headers_b)
        self.assertEqual(get_res.status_code, 403)
        self.assertIn("Access denied", get_res.json()["detail"])

        # 2. PUT
        put_res = self.client.put(
            f"/api/v1/projects/{self.proj_a_id}",
            headers=self.headers_b,
            json={"name": "Hacked Alpha Name"},
        )
        self.assertEqual(put_res.status_code, 403)
        # Verify name unchanged
        proj = repo.get_by_id("projects", self.proj_a_id)
        self.assertEqual(proj["name"], "Project Alpha Private")

        # 3. DELETE
        del_res = self.client.delete(f"/api/v1/projects/{self.proj_a_id}", headers=self.headers_b)
        self.assertEqual(del_res.status_code, 403)
        # Verify project still exists
        self.assertIsNotNone(repo.get_by_id("projects", self.proj_a_id))

    def test_09_user_b_cannot_access_user_a_datasets(self):
        """Case 9: User B cannot list or register datasets under User A's project."""
        # Seed dataset under Project A
        ds_a = repo.register_dataset(
            project_id=self.proj_a_id,
            name="Alpha_Secret_Dataset",
            task_type="binary_classification",
            target_column="target",
        )
        # User B listing Project A's datasets
        res = self.client.get(f"/api/v1/datasets?project_id={self.proj_a_id}", headers=self.headers_b)
        self.assertEqual(res.status_code, 403)

        # User B registering dataset under Project A
        reg_res = self.client.post(
            "/api/v1/datasets",
            headers=self.headers_b,
            json={
                "project_id": self.proj_a_id,
                "name": "Malicious_Dataset",
                "task_type": "binary_classification",
                "target_column": "target",
            },
        )
        self.assertEqual(reg_res.status_code, 403)

    def test_10_user_b_cannot_access_user_a_model_or_champion(self):
        """Case 10: User B cannot retrieve User A's model metadata or champion model."""
        # Seed champion model in Project A
        ds_a = repo.select("datasets", filters={"project_id": self.proj_a_id})[0]
        model_a = repo.register_model(
            project_id=self.proj_a_id,
            dataset_id=str(ds_a["id"]),
            name="Alpha_Champion_Model",
            task_type="binary_classification",
        )
        repo.create_model_version(
            model_id=str(model_a["id"]),
            version_number=1,
            model_type="RandomForestClassifier",
            storage_path="models/alpha_v1.joblib",
            metrics={"macro_f1": 0.95},
            is_champion=True,
        )

        # User B queries champion for Project A
        champ_res = self.client.get(f"/api/v1/models/champion?project_id={self.proj_a_id}", headers=self.headers_b)
        self.assertEqual(champ_res.status_code, 403)

        # User B listing models for Project A
        models_res = self.client.get(f"/api/v1/models?project_id={self.proj_a_id}", headers=self.headers_b)
        self.assertEqual(models_res.status_code, 403)

    def test_11_user_b_cannot_access_user_a_mlflow_runs(self):
        """Case 11: MLflow model history query enforces project ownership."""
        # Querying Project A history as User B must be denied
        res = self.client.get(f"/api/v1/models/history?project_id={self.proj_a_id}", headers=self.headers_b)
        self.assertEqual(res.status_code, 403)

    def test_12_user_b_cannot_access_user_a_orchestration_run(self):
        """Case 12: User B cannot access workflow execution traces for User A's project."""
        # Seed workflow run in Project A
        run_id = "workflow_run_alpha_secure_99"
        repo.store_workflow_run(
            run_id=run_id,
            project_id=self.proj_a_id,
            model_name="RandomForest",
            status="COMPLETED",
            state_snapshot={"secret_note": "Confidential Alpha Research"},
        )

        res = self.client.get(f"/api/v1/orchestration/runs/{run_id}", headers=self.headers_b)
        self.assertEqual(res.status_code, 403)

    def test_13_project_context_cannot_be_replaced_through_params(self):
        """Case 13: Passing another user's project_id in orchestration workflow is denied."""
        res = self.client.post(
            "/api/v1/orchestration/run",
            headers=self.headers_b,
            json={
                "project_id": self.proj_a_id,
                "policy_variant": "A0",
                "window_start": 2000,
                "window_size": 200,
            },
        )
        self.assertEqual(res.status_code, 403)

    def test_14_identically_named_projects_remain_isolated(self):
        """Case 14: Two different users with identical project names remain strictly partitioned."""
        same_name = "Fraud Detection MLOps"
        proj_a_same = repo.create_project(name=same_name, owner_id=self.user_a_id)
        proj_b_same = repo.create_project(name=same_name, owner_id=self.user_b_id)

        self.assertNotEqual(proj_a_same["id"], proj_b_same["id"])

        # User A querying status gets their project ID
        res_a = self.client.get(f"/api/v1/automl/project-status?project_name={same_name}", headers=self.headers_a)
        self.assertEqual(res_a.status_code, 200)
        self.assertEqual(res_a.json()["project_id"], str(proj_a_same["id"]))

        # User B querying status gets their project ID
        res_b = self.client.get(f"/api/v1/automl/project-status?project_name={same_name}", headers=self.headers_b)
        self.assertEqual(res_b.status_code, 200)
        self.assertEqual(res_b.json()["project_id"], str(proj_b_same["id"]))

    def test_15_collaborator_role_access(self):
        """Case 15: Authorized project members with viewer role can read but cannot delete."""
        shared_proj = repo.create_project(name="Shared Team Project", owner_id=self.user_a_id)
        shared_id = str(shared_proj["id"])

        # Add User B as viewer
        repo.insert("project_members", {
            "project_id": shared_id,
            "user_id": self.user_b_id,
            "role": "viewer",
        })

        # User B can view
        view_res = self.client.get(f"/api/v1/projects/{shared_id}", headers=self.headers_b)
        self.assertEqual(view_res.status_code, 200)

        # User B (viewer) cannot delete
        del_res = self.client.delete(f"/api/v1/projects/{shared_id}", headers=self.headers_b)
        self.assertEqual(del_res.status_code, 403)
        self.assertIn("Insufficient role", del_res.json()["detail"])

    # --------------------------------------------------------------------------
    # Persistence and Isolation Layers (Cases 16-20)
    # --------------------------------------------------------------------------

    def test_16_backend_authorization_boundary(self):
        """Case 16: Direct verify_project_ownership enforcement unit check."""
        user_a = AuthUser(id=self.user_a_id, email=self.user_a_email, display_name="Alpha")
        user_b = AuthUser(id=self.user_b_id, email=self.user_b_email, display_name="Beta")

        # User A succeeds on Project A
        p = verify_project_ownership(self.proj_a_id, user_a)
        self.assertEqual(p["id"], self.proj_a_id)

        # User B denied on Project A with 403
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as cm:
            verify_project_ownership(self.proj_a_id, user_b)
        self.assertEqual(cm.exception.status_code, 403)

    def test_17_password_hashing_security(self):
        """Case 17: Password hashing uses unique random salts and constant-time comparison."""
        pw = "SuperSecurePassword123!"
        h1 = hash_password(pw)
        h2 = hash_password(pw)
        self.assertNotEqual(h1, h2, "Salts must differ across hashes of same password")
        self.assertTrue(verify_password(pw, h1))
        self.assertTrue(verify_password(pw, h2))
        self.assertFalse(verify_password("WrongPassword!", h1))

    def test_18_failed_authorization_causes_no_unauthorized_state_change(self):
        """Case 18: An unauthorized update attempt results in zero database modifications."""
        original_desc = self.project_a.get("description", "")
        self.client.put(
            f"/api/v1/projects/{self.proj_a_id}",
            headers=self.headers_b,
            json={"description": "Unauthorized Alteration"},
        )
        current = repo.get_by_id("projects", self.proj_a_id)
        self.assertEqual(current.get("description"), original_desc)

    def test_19_local_fallback_store_enforces_isolation(self):
        """Case 19: Local store selects properly isolate owner_id records."""
        projs_a = repo.select("projects", filters={"owner_id": self.user_a_id})
        projs_b = repo.select("projects", filters={"owner_id": self.user_b_id})
        ids_a = {p["id"] for p in projs_a}
        ids_b = {p["id"] for p in projs_b}
        self.assertTrue(ids_a.isdisjoint(ids_b), "User A and User B projects must not intersect in local store")

    def test_20_stage_1_leakage_invariance_maintained(self):
        """Case 20: Preprocessing zero-leakage mathematical invariance from Stage 1 remains 100% intact."""
        from amda.agents.automl_tools import preprocess_features_tool, transform_and_split_tool
        from sklearn.model_selection import train_test_split
        df = pd.DataFrame({
            "f1": np.random.normal(0, 1, 100),
            "f2": np.random.uniform(0, 5, 100),
            "target": np.random.choice(["A", "B"], 100),
        })
        feat_df, y, f_names, _, _ = preprocess_features_tool(df, "target")
        X_train_1, _, _, _, _, _, prof_1, _ = transform_and_split_tool(feat_df, y, f_names, seed=42)

        # Find exact holdout test partition indices
        stratify = y if len(np.unique(y)) > 1 and np.min(np.bincount(y)) >= 2 else None
        _, test_indices = train_test_split(
            np.arange(len(feat_df)), test_size=0.2, random_state=42, stratify=stratify
        )

        # Mutate ONLY test data partition
        mutated_df = feat_df.copy()
        mutated_df.loc[test_indices, "f1"] += 999999.0
        X_train_2, _, _, _, _, _, prof_2, _ = transform_and_split_tool(mutated_df, y, f_names, seed=42)

        np.testing.assert_allclose(X_train_1, X_train_2, atol=1e-12)
        self.assertAlmostEqual(prof_1["f1"]["mean"], prof_2["f1"]["mean"], places=10)

    # --------------------------------------------------------------------------
    # Stage 2.2 Security Remediation Tests (Cases 21-27)
    # --------------------------------------------------------------------------

    def test_21_anonymous_access_denied_across_all_private_endpoints(self):
        """Case 21: Unauthenticated (anonymous) requests to all private endpoints must return 401."""
        private_endpoints = [
            ("GET", "/api/v1/models"),
            ("GET", "/api/v1/models/champion"),
            ("GET", "/api/v1/models/versions"),
            ("GET", "/api/v1/models/history"),
            ("POST", "/api/v1/automl/upload-dataset"),
            ("POST", "/api/v1/automl/run-pipeline"),
            ("GET", "/api/v1/automl/project-status"),
            ("POST", "/api/v1/automl/run-drift-pipeline"),
            ("POST", "/api/v1/orchestration/run"),
            ("GET", "/api/v1/orchestration/runs/any_run_id"),
            ("GET", "/api/v1/policy/decisions"),
        ]
        for method, endpoint in private_endpoints:
            if method == "GET":
                res = self.client.get(endpoint)
            else:
                res = self.client.post(endpoint, json={})
            self.assertEqual(
                res.status_code,
                401,
                f"Endpoint {method} {endpoint} must require authentication (got {res.status_code})",
            )
            self.assertIn("detail", res.json())

    def test_22_production_jwt_secret_enforcement(self):
        """Case 22: In production environment mode, missing or weak secret safely raises RuntimeError."""
        import os
        orig_secret = os.environ.get("AMDA_JWT_SECRET")
        try:
            # 1. Unset secret in production mode -> RuntimeError
            if "AMDA_JWT_SECRET" in os.environ:
                del os.environ["AMDA_JWT_SECRET"]
            if "JWT_SECRET" in os.environ:
                del os.environ["JWT_SECRET"]

            with self.assertRaises(RuntimeError) as cm:
                get_jwt_secret(env="production")
            self.assertIn("missing", str(cm.exception).lower())

            # 2. Too short secret (<32 chars) -> RuntimeError
            os.environ["AMDA_JWT_SECRET"] = "short_secret_123"
            with self.assertRaises(RuntimeError) as cm2:
                get_jwt_secret(env="production")
            self.assertIn("too short", str(cm2.exception).lower())

            # 3. Known development key in production -> RuntimeError
            os.environ["AMDA_JWT_SECRET"] = "amda_dev_secret_local_test_key_do_not_use_in_production_32bytes!"
            with self.assertRaises(RuntimeError) as cm3:
                get_jwt_secret(env="production")
            self.assertIn("development keys", str(cm3.exception).lower())

            # 4. Valid strong secret in production -> Succeeded
            strong_secret = "a_very_strong_cryptographically_secure_production_secret_key_2026_ok"
            os.environ["AMDA_JWT_SECRET"] = strong_secret
            ret = get_jwt_secret(env="production")
            self.assertEqual(ret, strong_secret)

            # 5. Development mode safely falls back
            del os.environ["AMDA_JWT_SECRET"]
            dev_ret = get_jwt_secret(env="development")
            self.assertTrue(len(dev_ret) >= 32)

        finally:
            if orig_secret is not None:
                os.environ["AMDA_JWT_SECRET"] = orig_secret
            elif "AMDA_JWT_SECRET" in os.environ:
                del os.environ["AMDA_JWT_SECRET"]

    def test_23_dataset_path_traversal_rejection(self):
        """Case 23: Path traversal sequences in dataset_id must be strictly rejected."""
        # 1. Directory traversal ../
        res1 = self.client.post(
            "/api/v1/automl/run-pipeline",
            headers=self.headers_a,
            json={
                "dataset_id": "../../etc/passwd",
                "target_column": "class",
            },
        )
        self.assertEqual(res1.status_code, 400)
        self.assertIn("Path traversal is not permitted", res1.json()["detail"])

        # 2. Absolute path outside user storage root
        res2 = self.client.post(
            "/api/v1/automl/run-pipeline",
            headers=self.headers_a,
            json={
                "dataset_id": "/etc/passwd",
                "target_column": "class",
            },
        )
        self.assertEqual(res2.status_code, 403)
        self.assertIn("Access denied", res2.json()["detail"])

    def test_24_cross_user_dataset_idor_prevention(self):
        """Case 24: User B attempting to execute pipeline using User A's uploaded file must be denied."""
        # Seed a dataset file in User A's private upload directory
        user_a_dir = Path("data/uploads") / self.user_a_id
        user_a_dir.mkdir(parents=True, exist_ok=True)
        secret_file = user_a_dir / "user_a_confidential.csv"
        secret_df = pd.DataFrame({"feat1": [1, 2, 3], "target": [0, 1, 0]})
        secret_df.to_csv(secret_file, index=False)

        # User B attempts to access User A's file
        res = self.client.post(
            "/api/v1/automl/run-pipeline",
            headers=self.headers_b,
            json={
                "dataset_id": str(secret_file),
                "target_column": "target",
            },
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn("Access denied", res.json()["detail"])

    def test_25_identically_named_projects_artifact_isolation(self):
        """Case 25: Two projects with identical names must generate distinct preprocessor and model artifacts."""
        from amda.agents.automl_tools import transform_and_split_tool
        from amda.models.registry import ModelRegistry
        import tempfile
        import shutil

        # Identical project names
        proj_name = "Collision Test Project"
        proj_1 = repo.create_project(name=proj_name, owner_id=self.user_a_id)
        proj_2 = repo.create_project(name=proj_name, owner_id=self.user_b_id)
        p1_id = str(proj_1["id"])
        p2_id = str(proj_2["id"])

        self.assertNotEqual(p1_id, p2_id)

        # Create dummy tabular data (40 rows to accommodate 10% validation stratification)
        df1 = pd.DataFrame({"colA": np.linspace(0.0, 10.0, 40)})
        y1 = np.array([0, 1] * 20)

        # Run transform for Project 1
        _, _, _, _, _, _, _, log1 = transform_and_split_tool(
            X=df1, y=y1, feature_names=["colA"], project_name=proj_name, project_id=p1_id
        )
        path1 = log1.details["preprocessor_path"]

        # Run transform for Project 2
        _, _, _, _, _, _, _, log2 = transform_and_split_tool(
            X=df1, y=y1, feature_names=["colA"], project_name=proj_name, project_id=p2_id
        )
        path2 = log2.details["preprocessor_path"]

        self.assertNotEqual(path1, path2, "Preprocessor artifact paths must not collide across projects")
        self.assertIn(p1_id, path1)
        self.assertIn(p2_id, path2)

        # ModelRegistry isolation
        tmp_dir = tempfile.mkdtemp()
        try:
            reg = ModelRegistry(base_storage_dir=tmp_dir)
            from sklearn.dummy import DummyClassifier
            m1 = DummyClassifier().fit(np.zeros((4, 1)), np.zeros(4))
            m2 = DummyClassifier().fit(np.zeros((4, 1)), np.zeros(4))

            reg1 = reg.register_model(
                model_name="Classifier",
                model_obj=m1,
                preprocessor_obj=m1,
                metrics={"acc": 0.8},
                feature_schema={"f": 1},
                project_id=p1_id,
                user_id=self.user_a_id,
            )

            reg2 = reg.register_model(
                model_name="Classifier",
                model_obj=m2,
                preprocessor_obj=m2,
                metrics={"acc": 0.9},
                feature_schema={"f": 1},
                project_id=p2_id,
                user_id=self.user_b_id,
            )

            self.assertNotEqual(reg1.model_id, reg2.model_id)
            self.assertNotEqual(reg1.artifact_path, reg2.artifact_path)

            # Cross-project load should raise PermissionError
            with self.assertRaises(PermissionError):
                reg.load_model_artifacts(reg1.model_id, project_id=p2_id)

        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_26_unauthorized_policy_decisions_isolation(self):
        """Case 26: User B cannot access User A's policy decisions."""
        # Store decision associated with Project A
        repo.insert(
            "policy_decisions",
            {
                "id": "decision_alpha_secret_99",
                "project_id": self.proj_a_id,
                "user_id": self.user_a_id,
                "window_id": "win_001",
                "selected_action": "RETRAIN",
                "decision_reason": "Severe concept drift detected in Project Alpha",
            },
        )

        # User B queries all decisions -> must not see Project A decision
        res = self.client.get("/api/v1/policy/decisions", headers=self.headers_b)
        self.assertEqual(res.status_code, 200)
        decisions = res.json()
        self.assertFalse(any(d.get("id") == "decision_alpha_secret_99" for d in decisions))

        # User B queries specifically Project A's decisions -> 403 Forbidden
        denied_res = self.client.get(f"/api/v1/policy/decisions?project_id={self.proj_a_id}", headers=self.headers_b)
        self.assertEqual(denied_res.status_code, 403)

    def test_27_public_endpoints_remain_accessible(self):
        """Case 27: Truly public endpoints (health, info, sample catalog, research tables) remain unauthenticated."""
        public_endpoints = [
            "/api/v1/health",
            "/api/v1/info",
            "/api/v1/automl/sample-datasets",
            "/api/v1/research/protocol",
            "/api/v1/research/benchmark-matrix",
        ]
        for ep in public_endpoints:
            res = self.client.get(ep)
            self.assertEqual(res.status_code, 200, f"Public endpoint {ep} should return 200 without auth")

    def test_28_production_cors_configuration(self):
        """Case 28: CORS configuration strictly enforces explicit origins in production and rejects wildcards."""
        import os

        # Test development default
        dev_origins = get_cors_origins(env="development")
        self.assertIn("http://localhost:5173", dev_origins)
        self.assertNotIn("*", dev_origins)

        # Test production with missing origins raises RuntimeError
        orig_env = os.environ.get("AMDA_ENV")
        orig_origins = os.environ.get("AMDA_ALLOWED_ORIGINS")
        try:
            os.environ.pop("AMDA_ALLOWED_ORIGINS", None)
            os.environ.pop("ALLOWED_ORIGINS", None)
            with self.assertRaises(RuntimeError) as cm:
                get_cors_origins(env="production")
            self.assertIn("Production security configuration error", str(cm.exception))

            # Test production with wildcard '*' raises RuntimeError
            os.environ["AMDA_ALLOWED_ORIGINS"] = "https://app.amda.ai, *"
            with self.assertRaises(RuntimeError) as cm:
                get_cors_origins(env="production")
            self.assertIn("Wildcard origins ('*') are strictly forbidden", str(cm.exception))

            # Test production with invalid scheme raises RuntimeError
            os.environ["AMDA_ALLOWED_ORIGINS"] = "ftp://invalid-scheme.com"
            with self.assertRaises(RuntimeError) as cm:
                get_cors_origins(env="production")
            self.assertIn("Invalid origin format", str(cm.exception))

            # Test production with valid explicit origins parses correctly
            os.environ["AMDA_ALLOWED_ORIGINS"] = "https://app.amda.ai, https://amda.internal:8443"
            prod_origins = get_cors_origins(env="production")
            self.assertEqual(prod_origins, ["https://app.amda.ai", "https://amda.internal:8443"])
        finally:
            if orig_env is not None:
                os.environ["AMDA_ENV"] = orig_env
            else:
                os.environ.pop("AMDA_ENV", None)
            if orig_origins is not None:
                os.environ["AMDA_ALLOWED_ORIGINS"] = orig_origins
            else:
                os.environ.pop("AMDA_ALLOWED_ORIGINS", None)

    def test_29_dataset_profile_fallback_prevention(self):
        """Case 29: Dataset profile endpoint prevents arbitrary fallback and enforces ownership."""
        # 1. Nonexistent dataset returns 404
        res = self.client.get("/api/v1/datasets/nonexistent_dataset_9999/profile", headers=self.headers_a)
        self.assertEqual(res.status_code, 404)
        self.assertIn("not found", res.json()["detail"].lower())

        # 2. Dataset belonging to Project A cannot be accessed by User B
        ds_a = repo.register_dataset(
            project_id=self.proj_a_id,
            name="alpha_secret_dataset",
            task_type="classification",
            target_column="label",
        )
        ds_a_id = str(ds_a["id"])

        # Insert cached profile in data_profiles for ds_a
        repo.insert(
            "data_profiles",
            {
                "dataset_id": ds_a_id,
                "summary_stats": {"row_count": 100, "columns": ["x", "y"], "target": "label"},
            },
        )

        # User B requests ds_a profile -> 403 Forbidden
        denied_res = self.client.get(f"/api/v1/datasets/{ds_a_id}/profile", headers=self.headers_b)
        self.assertEqual(denied_res.status_code, 403)

        # User A requests ds_a profile -> 200 OK with cached profile
        allowed_res = self.client.get(f"/api/v1/datasets/{ds_a_id}/profile", headers=self.headers_a)
        self.assertEqual(allowed_res.status_code, 200)
        self.assertEqual(allowed_res.json()["row_count"], 100)

        # 3. Arbitrary non-benchmark dataset with no profile and no file returns 404
        ds_empty = repo.register_dataset(
            project_id=self.proj_a_id,
            name="empty_unprofiled_dataset",
            task_type="classification",
            target_column="target",
        )
        empty_res = self.client.get(f"/api/v1/datasets/{ds_empty['id']}/profile", headers=self.headers_a)
        self.assertEqual(empty_res.status_code, 404)

    def test_30_policy_evaluate_project_isolation(self):
        """Case 30: Policy evaluate endpoint enforces project ownership and records audit linkage."""
        # Unauthenticated request specifying project_id -> 401
        unauth_res = self.client.post(
            "/api/v1/policy/evaluate",
            json={"project_id": self.proj_a_id, "sample_count": 100, "drift_severity": 0.2},
        )
        self.assertEqual(unauth_res.status_code, 401)

        # User B specifying User A's project_id -> 403 Forbidden
        forbidden_res = self.client.post(
            "/api/v1/policy/evaluate",
            json={"project_id": self.proj_a_id, "sample_count": 100, "drift_severity": 0.2},
            headers=self.headers_b,
        )
        self.assertEqual(forbidden_res.status_code, 403)

        # User A specifying User A's project_id -> 200 OK
        ok_res = self.client.post(
            "/api/v1/policy/evaluate",
            json={"project_id": self.proj_a_id, "sample_count": 100, "drift_severity": 0.2},
            headers=self.headers_a,
        )
        self.assertEqual(ok_res.status_code, 200)
        self.assertIn("selected_action", ok_res.json())

        # Verify decision stored with project_id and user_id in repository
        recent_decisions = repo.select("policy_decisions", filters={"project_id": self.proj_a_id})
        self.assertTrue(len(recent_decisions) > 0)
        latest = recent_decisions[-1]
        self.assertEqual(str(latest.get("project_id")), self.proj_a_id)
        self.assertEqual(str(latest.get("user_id")), self.user_a_id)


if __name__ == "__main__":
    unittest.main()
