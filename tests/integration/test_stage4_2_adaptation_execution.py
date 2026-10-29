"""AMDA Stage 4.2 Safe Adaptation Execution Engine Integration Tests.

Validates the complete execution contract:
1. Server-side authorization and cross-project tenant isolation.
2. Stale approval and fingerprint mismatch protection.
3. Strict finite state machine lifecycle transitions.
4. Fast-fail safeguard for unsupported UPDATE models (no silent full retrain).
5. Safe RETRAIN candidate execution with leak-free preprocessing.
6. Deterministic candidate validation gate (+0.0100 Macro-F1 margin) and rejection.
7. Strict incumbent champion immutability (zero automatic promotion).
8. REUSE no-op and SKIP rejection behavior.
9. Audit trail logging and idempotency protection.
"""

from __future__ import annotations
import uuid
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from sklearn.ensemble import RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier

from amda.api.app import app
from amda.api.security import create_access_token
from amda.persistence.repository import AMDARepository
from amda.models.registry import ModelRegistry
from amda.services.adaptation_execution_service import (
    AdaptationExecutionService,
    ExecutionStatus,
)


class BrokenPredictor:
    """Mock predictor that fails on predict to test fail-closed error handling."""
    def predict(self, X):
        raise ValueError("Simulated model internal prediction failure.")


class TestStage42AdaptationExecution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._run_ids = {}
        cls.client = TestClient(app)
        cls.repo = AMDARepository()
        cls.registry = ModelRegistry()

        # Tenant 1 (Authorized Owner)
        cls.user_1_id = f"user_t1_{uuid.uuid4().hex[:8]}"
        cls.token_1 = create_access_token(
            user_id=cls.user_1_id,
            email="tenant1@example.com",
            display_name="Tenant One",
            role="user",
        )
        cls.headers_1 = {"Authorization": f"Bearer {cls.token_1}"}

        # Tenant 2 (Unauthorized Attacker)
        cls.user_2_id = f"user_t2_{uuid.uuid4().hex[:8]}"
        cls.token_2 = create_access_token(
            user_id=cls.user_2_id,
            email="tenant2@example.com",
            display_name="Tenant Two",
            role="user",
        )
        cls.headers_2 = {"Authorization": f"Bearer {cls.token_2}"}

    def _setup_test_project_and_champion(
        self,
        algorithm: str = "random_forest",
        macro_f1: float = 0.85,
    ) -> Tuple[str, str, str, str]:
        """Sets up an isolated project with registered dataset, model, champion version, and baseline reference."""
        proj = self.repo.create_project(
            name=f"Stage42_Exec_Project_{uuid.uuid4().hex[:6]}",
            owner_id=self.user_1_id,
        )
        project_id = str(proj["id"])

        ds = self.repo.register_dataset(
            project_id=project_id,
            name="churn_dataset",
            task_type="binary_classification",
            target_column="churn",
        )
        dataset_id = str(ds["id"])

        # Create training data file for retrain tests
        data_dir = Path("data/uploads") / project_id
        data_dir.mkdir(parents=True, exist_ok=True)
        csv_path = data_dir / "train_batch.csv"

        np.random.seed(42)
        n_samples = 150
        feat1 = np.random.normal(0, 1, n_samples)
        df = pd.DataFrame({
            "feature_1": feat1,
            "feature_2": np.random.normal(5, 2, n_samples),
            "category_1": np.random.choice(["type_a", "type_b", "type_c"], n_samples),
            "churn": (feat1 > 0).astype(int),
        })
        df.to_csv(csv_path, index=False)

        dv = self.repo.create_dataset_version(
            dataset_id=dataset_id,
            version_number=1,
            row_count=n_samples,
            column_count=len(df.columns),
            sha256_hash="test_sha_hash",
            storage_path=str(csv_path),
            feature_names=["feature_1", "feature_2", "category_1"],
        )
        dataset_version_id = str(dv["id"])

        model_rec = self.repo.register_model(
            project_id=project_id,
            dataset_id=dataset_id,
            name="incumbent_classifier",
            task_type="binary_classification",
        )
        model_id = str(model_rec["id"])

        # Train and fit dummy model artifact and preprocessor
        from amda.agents.automl_tools import TabularPreprocessor
        prep = TabularPreprocessor(num_cols=["feature_1", "feature_2"], cat_cols=["category_1"])
        prep.fit(df[["feature_1", "feature_2", "category_1"]])
        X_trans = prep.transform(df[["feature_1", "feature_2", "category_1"]])

        if algorithm == "decision_tree":
            sk_model = DecisionTreeClassifier(random_state=42, max_depth=2)
            if macro_f1 >= 0.95:
                sk_model.fit(X_trans, df["churn"].values)
            else:
                shifted_labels = (feat1 > 1.2).astype(int)
                sk_model.fit(X_trans, shifted_labels)
        else:
            sk_model = RandomForestClassifier(n_estimators=10, random_state=42)
            if macro_f1 >= 0.95:
                sk_model.fit(X_trans, df["churn"].values)
            else:
                shifted_labels = (feat1 > 1.2).astype(int)
                sk_model.fit(X_trans, shifted_labels)

        import joblib
        model_dir = Path(f"artifacts/models/{project_id}/incumbent_classifier/v1")
        model_dir.mkdir(parents=True, exist_ok=True)
        art_path = model_dir / "model.joblib"
        prep_path = model_dir / "preprocessor.joblib"
        joblib.dump(sk_model, art_path)
        joblib.dump(prep, prep_path)

        mv = self.repo.create_model_version(
            model_id=model_id,
            version_number=1,
            storage_path=str(art_path),
            algorithm=algorithm,
            hyperparameters={"seed": 42},
            metrics={"accuracy": 0.88, "macro_f1": macro_f1},
            is_champion=True,
            dataset_version_id=dataset_version_id,
            status="active",
            preprocessor_artifact_hash="prep_hash_v1",
        )
        model_version_id = str(mv["id"])

        # Protocol v1.1: the champion's reference records its exact training file. RETRAIN (U13 window)
        # trains and gate-tests on the labelled batch of the triggering monitoring run only, so the batch
        # needs >= 100 rows for the 20% holdout to reach the gate's 20-row minimum.
        from amda.models.artifacts import file_sha256
        self.repo.store_reference_state(
            project_id=project_id,
            target_column="churn",
            feature_schema={"features": ["feature_1", "feature_2", "category_1"]},
            summary_stats={},
            model_version_id=model_version_id,
            model_id=model_id,
            dataset_id=dataset_id,
            dataset_version_id=dataset_version_id,
            preprocessor_path=str(prep_path),
            model_artifact_path=str(art_path),
            sample_count=n_samples,
            metadata={
                "reference_source": {"type": "upload", "path": str(csv_path), "sha256": file_sha256(csv_path)},
                "target_classes": ["0", "1"],
            },
        )
        n_batch = 200
        batch_feat1 = np.random.normal(0, 1, n_batch)
        batch_df = pd.DataFrame({
            "feature_1": batch_feat1,
            "feature_2": np.random.normal(5, 2, n_batch),
            "category_1": np.random.choice(["type_a", "type_b", "type_c"], n_batch),
            "churn": (batch_feat1 > 0).astype(int),
        })
        batch_path = data_dir / "monitoring_batch.csv"
        batch_df.to_csv(batch_path, index=False)
        run = self.repo.store_monitoring_run(
            project_id=project_id,
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=model_version_id,
            status="COMPLETED",
            sample_count=60,
            labels_available=True,
            calculation_config={
                "batch_source": {"type": "upload", "path": str(batch_path), "sha256": file_sha256(batch_path)},
            },
            run_id=str(uuid.uuid4()),
        )
        self._run_ids[project_id] = str(run["id"])

        return project_id, model_id, model_version_id, dataset_version_id

    # --------------------------------------------------------------------------
    # Test 1: Execution Plan Inspection and Authorization
    # --------------------------------------------------------------------------
    def test_01_execution_plan_inspection_and_authorization(self):
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()

        fingerprint = f"fp_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Severe distribution drift detected requiring retraining.",
            utility_scores={"RETRAIN": 0.95},
            feasible_actions=["RETRAIN", "REUSE"],
            evidence_snapshot={"distribution_severity": 0.72},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )
        decision_id = str(dec["id"])

        # Authorized inspection
        res = self.client.get(f"/api/v1/adaptation/decisions/{decision_id}/plan", headers=self.headers_1)
        self.assertEqual(res.status_code, 200)
        plan = res.json()
        self.assertEqual(plan["decision_id"], decision_id)
        self.assertEqual(plan["selected_action"], "RETRAIN")
        self.assertEqual(plan["evidence_fingerprint"], fingerprint)
        self.assertTrue(plan["can_execute"])
        self.assertFalse(plan["is_stale"])
        self.assertEqual(plan["acceptance_policy"]["metric"], "macro_f1")
        self.assertEqual(plan["acceptance_policy"]["margin_threshold"], 0.0100)

        # Cross-project unauthorized inspection (Tenant 2 gets 403 Forbidden)
        res_unauth = self.client.get(f"/api/v1/adaptation/decisions/{decision_id}/plan", headers=self.headers_2)
        self.assertEqual(res_unauth.status_code, 403)

    # --------------------------------------------------------------------------
    # Test 2: Approval Workflow & Stale Fingerprint Protection
    # --------------------------------------------------------------------------
    def test_02_approval_workflow_and_stale_fingerprint_protection(self):
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()

        fingerprint = f"fp_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Drift detected.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )
        decision_id = str(dec["id"])

        # 1. Stale fingerprint rejection (409 Conflict)
        res_mismatch = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={"expected_fingerprint": "wrong_fingerprint_hash", "review_notes": "Stale approval"},
            headers=self.headers_1,
        )
        self.assertEqual(res_mismatch.status_code, 409)
        self.assertIn("STALE_EVIDENCE_ERROR", res_mismatch.json()["detail"])

        # 2. Valid approval transitions to APPROVED
        res_ok = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={"expected_fingerprint": fingerprint, "review_notes": "Authorized by MLOps lead"},
            headers=self.headers_1,
        )
        self.assertEqual(res_ok.status_code, 200)
        job = res_ok.json()
        self.assertEqual(job["status"], "APPROVED")
        self.assertEqual(job["approved_by"], self.user_1_id)
        self.assertIsNotNone(job["approved_at"])
        self.assertEqual(job["idempotency_key"], f"exec_{decision_id}_{fingerprint}")

        # 3. Duplicate approval is idempotent
        res_dup = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        self.assertEqual(res_dup.status_code, 200)
        self.assertEqual(res_dup.json()["id"], job["id"])

    # --------------------------------------------------------------------------
    # Test 3: Approval Ineligible for SKIP Decisions
    # --------------------------------------------------------------------------
    def test_03_approval_ineligible_for_skip(self):
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()

        fingerprint = f"fp_skip_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="SKIP",
            decision_reason="Insufficient sample count.",
            utility_scores={},
            feasible_actions=["SKIP"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )
        decision_id = str(dec["id"])

        res = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("EXECUTION_INELIGIBLE_FOR_SKIP", res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 4: Rejection Workflow
    # --------------------------------------------------------------------------
    def test_04_rejection_workflow(self):
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()

        fingerprint = f"fp_rej_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="High drift.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )
        decision_id = str(dec["id"])

        # Rejection requires non-empty reason
        res_empty = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/reject",
            json={"rejection_reason": "   ", "expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        self.assertEqual(res_empty.status_code, 400)

        # Valid rejection transitions to REJECTED
        res_ok = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/reject",
            json={
                "rejection_reason": "Upstream sensor calibration will be reverted tomorrow.",
                "expected_fingerprint": fingerprint,
            },
            headers=self.headers_1,
        )
        self.assertEqual(res_ok.status_code, 200)
        job = res_ok.json()
        self.assertEqual(job["status"], "REJECTED")
        self.assertIn("sensor calibration", job["rejection_reason"])

    # --------------------------------------------------------------------------
    # Test 5: State Machine Transition Contract Enforcement
    # --------------------------------------------------------------------------
    def test_05_state_machine_transition_contract(self):
        service = AdaptationExecutionService(self.repo, self.registry)

        # Valid transitions
        service._validate_transition("PENDING_APPROVAL", "APPROVED")
        service._validate_transition("APPROVED", "RUNNING")
        service._validate_transition("RUNNING", "SUCCEEDED")
        service._validate_transition("RUNNING", "FAILED")
        service._validate_transition("APPROVED", "CANCELLED")

        # Invalid transitions raise 400
        with self.assertRaises(Exception):
            service._validate_transition("PENDING_APPROVAL", "SUCCEEDED")

        with self.assertRaises(Exception):
            service._validate_transition("SUCCEEDED", "RUNNING")

        with self.assertRaises(Exception):
            service._validate_transition("CANCELLED", "APPROVED")

    # --------------------------------------------------------------------------
    # Test 6: Unsupported UPDATE Model Fails Fast (No Silent Full Retraining)
    # --------------------------------------------------------------------------
    def test_06_unsupported_incremental_model_fails_fast(self):
        # Setup champion with RandomForestClassifier (which does NOT support partial_fit)
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion(algorithm="random_forest")

        fingerprint = f"fp_upd_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="UPDATE",
            decision_reason="Incremental drift requires update.",
            utility_scores={},
            feasible_actions=["UPDATE"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )
        decision_id = str(dec["id"])

        # Approve recommendation
        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        self.assertEqual(app_res.status_code, 200)
        exec_id = app_res.json()["id"]

        # Start execution
        start_res = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_1,
        )
        self.assertEqual(start_res.status_code, 200)
        exec_job = start_res.json()

        # Must fail fast because RandomForest does not implement partial_fit
        self.assertEqual(exec_job["status"], "FAILED")
        self.assertIn("UNSUPPORTED_INCREMENTAL_MODEL", exec_job["error_details"])
        self.assertIn("partial_fit", exec_job["error_details"])

        # Verify Incumbent Champion is completely untouched
        champ_tuple = self.repo.get_champion_model_version(project_id)
        self.assertIsNotNone(champ_tuple)
        _, current_champ = champ_tuple
        self.assertEqual(str(current_champ["id"]), mv_id)
        self.assertTrue(current_champ["is_champion"])

    # --------------------------------------------------------------------------
    # Test 7: Safe RETRAIN Candidate Execution & Champion Protection
    # --------------------------------------------------------------------------
    def test_07_safe_retrain_candidate_execution_and_champion_protection(self):
        # Set incumbent champion with low macro_f1 (0.50) so retrained candidate will beat it
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion(
            algorithm="random_forest",
            macro_f1=0.50,
        )

        fingerprint = f"fp_retrain_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Severe distribution drift.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )
        decision_id = str(dec["id"])

        # 1. Approve
        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        self.assertEqual(app_res.status_code, 200)
        exec_id = app_res.json()["id"]

        # 2. Start Execution
        start_res = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_1,
        )
        self.assertEqual(start_res.status_code, 200)
        job = start_res.json()

        self.assertEqual(job["status"], "SUCCEEDED")
        metrics = job["execution_metrics"]
        self.assertTrue(metrics["candidate_trained"])
        self.assertTrue(metrics["passed_validation"])
        self.assertFalse(metrics["champion_promoted"])  # Strict Stage 4.2 guarantee!
        self.assertGreaterEqual(metrics["gain"], 0.0100)

        # 3. Verify Candidate Model registered in database as candidate (NOT champion)
        candidate_version_id = job["candidate_model_version_id"]
        self.assertIsNotNone(candidate_version_id)
        cand_ver = self.repo.get_by_id("model_versions", candidate_version_id)
        self.assertIsNotNone(cand_ver)
        self.assertEqual(cand_ver["status"], "candidate")
        self.assertFalse(cand_ver["is_champion"])  # Never promoted in Stage 4.2!

        # 4. Verify Incumbent Champion remains active and untouched
        champ_tuple = self.repo.get_champion_model_version(project_id)
        self.assertIsNotNone(champ_tuple)
        _, current_champ = champ_tuple
        self.assertEqual(str(current_champ["id"]), mv_id)
        self.assertTrue(current_champ["is_champion"])
        self.assertEqual(current_champ["status"], "active")

        # 5. Verify Candidate Validation record exists
        val_records = self.repo.get_candidate_validations(exec_id)
        self.assertEqual(len(val_records), 1)
        self.assertTrue(val_records[0]["passed"])
        self.assertEqual(val_records[0]["candidate_model_version_id"], candidate_version_id)
        self.assertEqual(val_records[0]["baseline_model_version_id"], mv_id)

    # --------------------------------------------------------------------------
    # Test 8: Candidate Validation Rejection (Insufficient Gain)
    # --------------------------------------------------------------------------
    def test_08_candidate_validation_insufficient_gain_rejection(self):
        # Set incumbent champion with perfect macro_f1 (1.00) so candidate cannot achieve +0.0100 gain
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion(
            algorithm="decision_tree",
            macro_f1=1.00,
        )

        fingerprint = f"fp_failgate_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Virtual drift test.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )
        decision_id = str(dec["id"])

        # Approve and execute
        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        exec_id = app_res.json()["id"]

        start_res = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_1,
        )
        job = start_res.json()

        self.assertEqual(job["status"], "SUCCEEDED")
        metrics = job["execution_metrics"]
        self.assertFalse(metrics["passed_validation"])  # Rejection by gate!
        self.assertTrue(len(metrics["rejection_reasons"]) > 0)
        self.assertTrue(
            any("INSUFFICIENT" in r or "UNCERTAINTY" in r for r in metrics["rejection_reasons"])
        )

        # Candidate marked rejected
        cand_ver = self.repo.get_by_id("model_versions", job["candidate_model_version_id"])
        self.assertEqual(cand_ver["status"], "rejected")

        # Incumbent Champion preserved
        _, current_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(current_champ["id"]), mv_id)
        self.assertTrue(current_champ["is_champion"])

    # --------------------------------------------------------------------------
    # Test 9: REUSE No-Op Execution
    # --------------------------------------------------------------------------
    def test_09_legacy_reuse_without_historical_target_fails_explicitly(self):
        """Policy v1.1: REUSE means switching to a historical champion. A pre-v1.1 REUSE decision
        (old meaning: keep the champion) names no target and must not be reported as executed."""
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()

        fingerprint = f"fp_reuse_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="REUSE",
            decision_reason="No significant drift.",
            utility_scores={},
            feasible_actions=["REUSE"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )
        decision_id = str(dec["id"])

        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        exec_id = app_res.json()["id"]

        start_res = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_1,
        )
        job = start_res.json()

        self.assertEqual(job["status"], "FAILED")
        self.assertIn("LEGACY_DECISION_SEMANTICS", job["error_details"])
        champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(champ[1]["id"]), mv_id, "Champion must be unchanged")

    # --------------------------------------------------------------------------
    # Test 10: Cancellation Workflow
    # --------------------------------------------------------------------------
    def test_10_cancellation_workflow(self):
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()

        fingerprint = f"fp_cancel_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Drift detected.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )
        decision_id = str(dec["id"])

        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        exec_id = app_res.json()["id"]

        # Cancel job
        cancel_res = self.client.post(
            f"/api/v1/adaptation/executions/{exec_id}/cancel",
            headers=self.headers_1,
        )
        self.assertEqual(cancel_res.status_code, 200)
        self.assertEqual(cancel_res.json()["status"], "CANCELLED")

        # Attempting to start a cancelled job raises 400
        start_res = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_1,
        )
        self.assertEqual(start_res.status_code, 400)

    # --------------------------------------------------------------------------
    # Test 11: Cross-Project Authorization Enforcement on Execution Endpoints
    # --------------------------------------------------------------------------
    def test_11_cross_project_authorization_enforcement(self):
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()

        fingerprint = f"fp_sec_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Security test.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )
        decision_id = str(dec["id"])

        # Tenant 1 approves
        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        exec_id = app_res.json()["id"]

        # Tenant 2 attempts to get job details (403 Forbidden)
        res_get = self.client.get(f"/api/v1/adaptation/executions/{exec_id}", headers=self.headers_2)
        self.assertEqual(res_get.status_code, 403)

        # Tenant 2 attempts to start job (403 Forbidden)
        res_start = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_2,
        )
        self.assertEqual(res_start.status_code, 403)

        # Tenant 2 attempts to cancel job (403 Forbidden)
        res_cancel = self.client.post(
            f"/api/v1/adaptation/executions/{exec_id}/cancel",
            headers=self.headers_2,
        )
        self.assertEqual(res_cancel.status_code, 403)

        # Tenant 2 attempts to list jobs for Tenant 1's project (403 Forbidden)
        res_list = self.client.get(f"/api/v1/adaptation/projects/{project_id}/executions", headers=self.headers_2)
        self.assertEqual(res_list.status_code, 403)

    # --------------------------------------------------------------------------
    # Remediation Verification Tests (Stage 4.2.2)
    # --------------------------------------------------------------------------

    def test_def_exec_01_dataset_resolution_fails_closed_404(self):
        """DEF-EXEC-01: Verifies retrain fails closed with 404 if project datasets are missing."""
        # Create project with champion but NO valid dataset version files
        proj = self.repo.create_project(name="proj_no_dataset", owner_id=self.user_1_id)
        project_id = str(proj["id"])

        ds = self.repo.register_dataset(
            project_id=project_id,
            name="empty_dataset",
            task_type="binary_classification",
            target_column="churn",
        )
        model_rec = self.repo.register_model(
            project_id=project_id,
            dataset_id=str(ds["id"]),
            name="test_model",
            task_type="binary_classification",
        )
        mv = self.repo.create_model_version(
            model_id=str(model_rec["id"]),
            version_number=1,
            storage_path="nonexistent/model.joblib",
            algorithm="random_forest",
            metrics={"macro_f1": 0.80},
            is_champion=True,
            status="active",
        )

        fingerprint = f"fp_failclosed_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Testing fail-closed dataset resolution.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=str(model_rec["id"]),
            model_version_id=str(mv["id"]),
            evidence_fingerprint=fingerprint,
        )

        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{dec['id']}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        self.assertEqual(app_res.status_code, 200)
        exec_id = app_res.json()["id"]

        start_res = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_1,
        )
        job = start_res.json()
        self.assertEqual(job["status"], "FAILED")
        self.assertIn("DATASET_RESOLUTION_FAILED", job["error_details"])

    def test_def_exec_02_fair_head_to_head_evaluation_on_identical_holdout(self):
        """DEF-EXEC-02: Verifies champion and candidate are evaluated head-to-head on identical test rows."""
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion(
            algorithm="decision_tree",
            macro_f1=0.70,
        )

        # Ensure champion model artifact is genuinely fitted with TabularPreprocessor
        import joblib
        from sklearn.tree import DecisionTreeClassifier
        from amda.agents.automl_tools import TabularPreprocessor

        dv = self.repo.get_by_id("dataset_versions", dv_id)
        df = pd.read_csv(dv["storage_path"])

        prep = TabularPreprocessor(num_cols=["feature_1", "feature_2"], cat_cols=["category_1"])
        prep.fit(df[["feature_1", "feature_2", "category_1"]])
        X_trans = prep.transform(df[["feature_1", "feature_2", "category_1"]])
        sk_model = DecisionTreeClassifier(random_state=42, max_depth=3)
        sk_model.fit(X_trans, df["churn"].values)

        model_dir = Path(f"artifacts/models/{project_id}/incumbent_classifier/v1")
        joblib.dump(sk_model, model_dir / "model.joblib")
        joblib.dump(prep, model_dir / "preprocessor.joblib")

        fingerprint = f"fp_fair_eval_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Testing fair evaluation parity.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )

        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{dec['id']}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        exec_id = app_res.json()["id"]

        start_res = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_1,
        )
        job = start_res.json()
        self.assertEqual(job["status"], "SUCCEEDED")
        metrics = job["execution_metrics"]
        self.assertEqual(metrics["evaluation_mode"], "HEAD_TO_HEAD_HOLDOUT")
        self.assertIn("accuracy_gain", metrics)

    def test_def_exec_04_missing_or_empty_fingerprint_rejected(self):
        """DEF-EXEC-04: Verifies approval fails if expected_fingerprint is missing, empty, or whitespace."""
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()
        fingerprint = f"fp_gate_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Fingerprint gate test.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )
        decision_id = str(dec["id"])

        # 1. Missing fingerprint field in JSON -> 422 Unprocessable Entity
        res_missing = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={},
            headers=self.headers_1,
        )
        self.assertEqual(res_missing.status_code, 422)

        # 2. Empty string fingerprint -> 422 or 400
        res_empty = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={"expected_fingerprint": ""},
            headers=self.headers_1,
        )
        self.assertIn(res_empty.status_code, (400, 422))

        # 3. Whitespace-only fingerprint -> 400 Bad Request
        res_ws = self.client.post(
            f"/api/v1/adaptation/decisions/{decision_id}/approve",
            json={"expected_fingerprint": "   "},
            headers=self.headers_1,
        )
        self.assertEqual(res_ws.status_code, 400)
        self.assertIn("MISSING_FINGERPRINT_ERROR", res_ws.json()["detail"])

    def test_def_exec_05_concurrent_state_transition_race_protection(self):
        """DEF-EXEC-05: Verifies optimistic locking blocks concurrent or invalid state transitions."""
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()
        fingerprint = f"fp_race_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="REUSE",
            decision_reason="Concurrency test.",
            utility_scores={},
            feasible_actions=["REUSE"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )

        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{dec['id']}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        exec_id = app_res.json()["id"]

        # 1. State machine check rejects invalid status transition with 400 Bad Request
        self.repo.update_adaptation_execution(exec_id, {"status": "FAILED"})
        start_res = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_1,
        )
        self.assertEqual(start_res.status_code, 400)
        self.assertIn("Illegal execution lifecycle transition", start_res.json()["detail"])

        # 2. Database-level optimistic locking: atomic update fails if current status does not match
        res_atomic = self.repo.atomic_transition_adaptation_execution_status(
            execution_id=exec_id,
            expected_prior_status="APPROVED",
            new_status="RUNNING",
        )
        self.assertIsNone(res_atomic)  # Rejected by conditional lock!

    # --------------------------------------------------------------------------
    # Stage 4.2.4 Final Execution-Safety Remediation Tests
    # --------------------------------------------------------------------------

    def test_stage4_2_4_missing_incumbent_artifact_fails_closed(self):
        """DEF-EXEC-02: Fails closed when incumbent champion model artifact is missing from disk."""
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()
        art_path = Path(f"artifacts/models/{project_id}/incumbent_classifier/v1/model.joblib")
        if art_path.exists():
            art_path.unlink()

        fingerprint = f"fp_missing_art_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Missing artifact test.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )

        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{dec['id']}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        exec_id = app_res.json()["id"]

        start_res = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_1,
        )
        job = start_res.json()
        self.assertEqual(job["status"], "FAILED")
        self.assertIn("INCUMBENT_EVALUATION_FAILED", job["error_details"])
        self.assertIn("model artifact file not found", job["error_details"])

        # Incumbent Champion preserved and untouched
        champ_tuple = self.repo.get_champion_model_version(project_id)
        self.assertIsNotNone(champ_tuple)
        _, current_champ = champ_tuple
        self.assertEqual(str(current_champ["id"]), mv_id)
        self.assertTrue(current_champ["is_champion"])

    def test_stage4_2_4_corrupted_incumbent_artifact_fails_closed(self):
        """DEF-EXEC-02: Fails closed when incumbent champion model artifact is corrupted/unreadable."""
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()
        art_path = Path(f"artifacts/models/{project_id}/incumbent_classifier/v1/model.joblib")
        art_path.write_bytes(b"INVALID_CORRUPTED_JOB_DATA")

        fingerprint = f"fp_corrupted_art_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Corrupted artifact test.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )

        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{dec['id']}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        exec_id = app_res.json()["id"]

        start_res = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_1,
        )
        job = start_res.json()
        self.assertEqual(job["status"], "FAILED")
        self.assertIn("INCUMBENT_EVALUATION_FAILED", job["error_details"])
        self.assertIn("could not be loaded", job["error_details"])

        # Incumbent Champion preserved
        _, current_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(current_champ["id"]), mv_id)
        self.assertTrue(current_champ["is_champion"])

    def test_stage4_2_4_missing_or_incompatible_preprocessor_fails_closed(self):
        """DEF-EXEC-02: Fails closed when incumbent champion preprocessor is missing."""
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()
        prep_path = Path(f"artifacts/models/{project_id}/incumbent_classifier/v1/preprocessor.joblib")
        if prep_path.exists():
            prep_path.unlink()

        fingerprint = f"fp_missing_prep_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Missing preprocessor test.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )

        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{dec['id']}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        exec_id = app_res.json()["id"]

        start_res = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_1,
        )
        job = start_res.json()
        self.assertEqual(job["status"], "FAILED")
        self.assertIn("INCUMBENT_EVALUATION_FAILED", job["error_details"])
        self.assertIn("preprocessor artifact file not found", job["error_details"])

        # Incumbent Champion preserved
        _, current_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(current_champ["id"]), mv_id)
        self.assertTrue(current_champ["is_champion"])

    def test_stage4_2_4_incumbent_prediction_failure_fails_closed(self):
        """DEF-EXEC-02: Fails closed when incumbent champion predict method throws an error."""
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()
        art_path = Path(f"artifacts/models/{project_id}/incumbent_classifier/v1/model.joblib")

        # Save an invalid mock model that raises on predict
        import joblib
        joblib.dump(BrokenPredictor(), art_path)

        fingerprint = f"fp_pred_fail_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="RETRAIN",
            decision_reason="Broken predictor test.",
            utility_scores={},
            feasible_actions=["RETRAIN"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )

        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{dec['id']}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        exec_id = app_res.json()["id"]

        start_res = self.client.post(
            "/api/v1/adaptation/executions/start",
            json={"execution_id": exec_id},
            headers=self.headers_1,
        )
        job = start_res.json()
        self.assertEqual(job["status"], "FAILED")
        self.assertIn("INCUMBENT_EVALUATION_FAILED", job["error_details"])
        self.assertIn("prediction or evaluation failed", job["error_details"])

        # Incumbent Champion preserved
        _, current_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(current_champ["id"]), mv_id)
        self.assertTrue(current_champ["is_champion"])

    def test_stage4_2_4_competing_state_transitions_optimistic_locking(self):
        """DEF-EXEC-05: Verifies that competing transitions from same prior state fail atomically."""
        project_id, model_id, mv_id, dv_id = self._setup_test_project_and_champion()
        fingerprint = f"fp_compete_{uuid.uuid4().hex}"
        dec = self.repo.store_policy_decision(
            window_id=None,
            policy_variant="A0",
            selected_action="REUSE",
            decision_reason="Concurrency compete test.",
            utility_scores={},
            feasible_actions=["REUSE"],
            evidence_snapshot={},
            project_id=project_id,
            monitoring_run_id=self._run_ids.get(project_id),
            user_id=self.user_1_id,
            model_id=model_id,
            model_version_id=mv_id,
            evidence_fingerprint=fingerprint,
        )

        app_res = self.client.post(
            f"/api/v1/adaptation/decisions/{dec['id']}/approve",
            json={"expected_fingerprint": fingerprint},
            headers=self.headers_1,
        )
        exec_id = app_res.json()["id"]

        # Worker 1 transitions APPROVED -> RUNNING (succeeds)
        w1_res = self.repo.atomic_transition_adaptation_execution_status(
            execution_id=exec_id,
            expected_prior_status="APPROVED",
            new_status="RUNNING",
        )
        self.assertIsNotNone(w1_res)
        self.assertEqual(w1_res["status"], "RUNNING")

        # Worker 2 concurrently attempts APPROVED -> RUNNING (fails, returning None)
        w2_res = self.repo.atomic_transition_adaptation_execution_status(
            execution_id=exec_id,
            expected_prior_status="APPROVED",
            new_status="RUNNING",
        )
        self.assertIsNone(w2_res)  # Atomic lock prevented duplicate execution!

        # Worker 3 concurrently attempts APPROVED -> CANCELLED (fails, returning None)
        w3_res = self.repo.atomic_transition_adaptation_execution_status(
            execution_id=exec_id,
            expected_prior_status="APPROVED",
            new_status="CANCELLED",
        )
        self.assertIsNone(w3_res)


if __name__ == "__main__":
    unittest.main()
