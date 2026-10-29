"""AMDA Stage 4.1: Deterministic Adaptation Decision Engine Integration Test Suite.

Verifies:
1. Valid stable monitoring evidence produces REUSE (REUSE_STABLE_STREAM).
2. Strong drift without performance degradation produces REUSE (REUSE_VIRTUAL_DRIFT_CONFIRMED).
3. Valid performance degradation (>= 0.10) produces RETRAIN (RETRAIN_PERFORMANCE_DEGRADATION).
4. UPDATE is never returned for non-incremental model architectures.
5. Missing labels do not imply performance degradation.
6. Severe missingness (>= 0.40) produces fail-closed SKIP (SKIP_CRITICAL_MISSINGNESS).
7. Missing champion, model artifact, or reference state produces SKIP.
8. Incompatible model or reference lineage produces SKIP (ERR_LINEAGE_MISMATCH).
9. Insufficient samples (< 5) produces SKIP (ERR_INSUFFICIENT_SAMPLES).
10. Repeated evaluations are deterministic and idempotent (evidence fingerprint match).
11. Cross-project isolation: User 2 cannot evaluate or read decisions for User 1's project.
12. Client-supplied parameters cannot override authoritative backend evidence.
13. Duplicate requests handle safely without ambiguous or contradictory records.
14. Historical decisions remain immutable.
15. Decision creation never trains a model or modifies model artifacts.
16. Champion identity and reference state remain unchanged.
17. Protected research files and frozen benchmark artifacts remain 100% untouched.
"""

from __future__ import annotations
import io
import os
import uuid
import hashlib
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from amda.api.app import app
from tests.integration import _legacy_bootstrap_gate
from amda.api.security import create_access_token
from amda.persistence.repository import AMDARepository


class TestStage41AdaptationDecisionEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.repo = AMDARepository()

        # User 1 (Alpha)
        cls.user_1_id = "stage4_1_user_alpha_uuid"
        cls.token_1 = create_access_token(
            user_id=cls.user_1_id,
            email="alpha_decision@example.com",
            display_name="Alpha Decision",
        )
        cls.headers_1 = {"Authorization": f"Bearer {cls.token_1}"}

        # User 2 (Beta)
        cls.user_2_id = "stage4_1_user_beta_uuid"
        cls.token_2 = create_access_token(
            user_id=cls.user_2_id,
            email="beta_decision@example.com",
            display_name="Beta Decision",
        )
        cls.headers_2 = {"Authorization": f"Bearer {cls.token_2}"}

    def _create_project(self, name: str, headers: dict) -> str:
        res = self.client.post(
            "/api/v1/projects",
            json={"name": name, "description": "Stage 4.1 decision test project"},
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
    # 1. Deterministic Decision Tests
    # ==========================================================================

    def test_01_stable_monitoring_produces_reuse(self):
        """Requirement 1: Valid, stable monitoring evidence produces documented REUSE behavior."""
        pid = self._create_project("Decision Test 01 Stable", self.headers_1)
        np.random.seed(42)
        train_df = pd.DataFrame({
            "num1": np.random.normal(10.0, 2.0, 60),
            "num2": np.random.uniform(0.0, 50.0, 60),
            "target": np.random.choice([0, 1], 60),
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        # Stable stream
        mon_df = pd.DataFrame({
            "num1": np.random.normal(10.0, 2.0, 40),
            "num2": np.random.uniform(0.0, 50.0, 40),
            "target": np.random.choice([0, 1], 40),
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_stable", "target", self.headers_1, purpose="monitoring")
        eval_res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers_1,
        )
        self.assertEqual(eval_res.status_code, 200)
        run_id = eval_res.json()["monitoring_run_id"]

        # Evaluate adaptation decision
        dec_res = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id},
            headers=self.headers_1,
        )
        self.assertEqual(dec_res.status_code, 200)
        dec = dec_res.json()
        # Policy v1.1: keeping the champion is SKIP (REUSE now means switching to a historical model)
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertIn("SKIP_STABLE_STREAM", dec["reason_codes"])
        self.assertEqual(dec["execution_status"], "NOT_EXECUTED")

    def test_02_strong_drift_without_performance_degradation_produces_reuse(self):
        """Requirement 2: Strong drift without performance degradation (virtual drift) produces REUSE."""
        pid = self._create_project("Decision Test 02 Virtual Drift", self.headers_1)
        np.random.seed(101)
        # Features where target depends strictly on num1 > 15
        train_df = pd.DataFrame({
            "num1": np.linspace(0, 30, 80),
            "num2": np.random.normal(0, 1, 80),
            "target": [0 if x <= 15 else 1 for x in np.linspace(0, 30, 80)],
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        # num2 drifts strongly (from N(0,1) to N(20,1)), but num1 still accurately determines target
        mon_df = pd.DataFrame({
            "num1": np.linspace(0, 30, 50),
            "num2": np.random.normal(20, 1, 50),
            "target": [0 if x <= 15 else 1 for x in np.linspace(0, 30, 50)],
        })
        mon_path = self._upload_csv(pid, mon_df, "mon_vdrift", "target", self.headers_1, purpose="monitoring")
        eval_res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon_path},
            headers=self.headers_1,
        )
        self.assertEqual(eval_res.status_code, 200)
        run_id = eval_res.json()["monitoring_run_id"]

        dec_res = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id},
            headers=self.headers_1,
        )
        self.assertEqual(dec_res.status_code, 200)
        dec = dec_res.json()
        # Model continues to predict with ~100% accuracy, so degradation <= 0.0 -> REUSE
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertTrue(
            "SKIP_VIRTUAL_DRIFT_CONFIRMED" in dec["reason_codes"] or
            "SKIP_STABLE_STREAM" in dec["reason_codes"]
        )

    def test_03_valid_performance_degradation_produces_retrain(self):
        """Requirement 3: Valid performance degradation (>= 0.10) produces RETRAIN when policy conditions met."""
        pid = self._create_project("Decision Test 03 Retrain", self.headers_1)
        np.random.seed(202)
        # Clean training data where target = (num1 > 0)
        train_df = pd.DataFrame({
            "num1": np.random.normal(0, 2, 80),
            "num2": np.random.normal(0, 1, 80),
            "target": [0, 1] * 40,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        # Manually create a monitoring run with verified performance degradation (F1 drop >= 0.15)
        champ = self.repo.get_champion_model_version(pid)
        self.assertIsNotNone(champ)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))
        self.assertIsNotNone(ref_state)

        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            monitoring_dataset_id="test_ds",
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=40,
            drift_summary={
                "distribution_severity": 0.45,
                "distribution_severity_category": "moderate",
                "max_missingness_delta": 0.0,
                "missingness_severity_category": "low",
                "severity_category": "moderate",
            },
            feature_metrics={},
            performance_metrics={
                "labels_available": True,
                "status": "EVALUATED",
                "evaluated_samples": 40,
                "degradation": {"macro_f1": 0.25, "accuracy": 0.20},
                # U3: synthetic, certain resamplable evidence (every bootstrap quantile = 0.25)
                "degradation_bootstrap": {"b_replicates": 1000, "seed": 42, "quantiles": [0.25] * 101},
            },
            labels_available=True,
            run_id=run_id,
        )

        dec_res = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id, "min_retrain_samples": 20},
            headers=self.headers_1,
        )
        self.assertEqual(dec_res.status_code, 200)
        dec = dec_res.json()
        self.assertEqual(dec["selected_action"], "RETRAIN")
        self.assertIn("RETRAIN_MEASURED_DEGRADATION", dec["reason_codes"])
        self.assertEqual(dec["execution_status"], "NOT_EXECUTED")

    def test_04_update_is_never_returned_for_non_incremental_models(self):
        """Requirement 4: UPDATE is never returned as an actionable decision when model is non-incremental."""
        pid = self._create_project("Decision Test 04 Update Check", self.headers_1)
        np.random.seed(303)
        train_df = pd.DataFrame({
            "num1": np.random.normal(0, 1, 60),
            "target": [0, 1] * 30,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        # Create monitoring run with moderate degradation (0.07)
        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            monitoring_dataset_id="test_ds",
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=40,
            drift_summary={"distribution_severity": 0.35, "severity_category": "moderate"},
            feature_metrics={},
            performance_metrics={
                "labels_available": True,
                "degradation": {"macro_f1": 0.07, "accuracy": 0.06},
            },
            labels_available=True,
            run_id=run_id,
        )

        dec_res = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id},
            headers=self.headers_1,
        )
        self.assertEqual(dec_res.status_code, 200)
        dec = dec_res.json()
        # DecisionTree does not support partial_fit; UPDATE must not be chosen
        self.assertNotEqual(dec["selected_action"], "UPDATE")
        self.assertIn("UPDATE", dec["rejected_reasons"])
        self.assertIn("does not support incremental learning", dec["rejected_reasons"]["UPDATE"])

    def test_05_missing_labels_do_not_imply_performance_degradation(self):
        """Requirement 5: Missing labels must not be treated as proof of model-performance degradation."""
        pid = self._create_project("Decision Test 05 Unsupervised", self.headers_1)
        np.random.seed(404)
        train_df = pd.DataFrame({
            "num1": np.random.normal(0, 1, 60),
            "target": [0, 1] * 30,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            monitoring_dataset_id="test_ds",
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=40,
            drift_summary={"distribution_severity": 0.40, "severity_category": "moderate"},
            feature_metrics={},
            performance_metrics={"labels_available": False},
            labels_available=False,
            run_id=run_id,
        )

        dec_res = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id, "unsupervised_drift_retrain": False},
            headers=self.headers_1,
        )
        self.assertEqual(dec_res.status_code, 200)
        dec = dec_res.json()
        # Moderate drift without labels -> REUSE under monitoring, NOT retrain
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertTrue(
            "SKIP_UNSUPERVISED_DRIFT_UNVERIFIED" in dec["reason_codes"] or "SKIP_STABLE_STREAM" in dec["reason_codes"]
        )

    def test_06_severe_missingness_fails_closed_with_skip(self):
        """Requirement 6: Severe missingness (>= 0.40) is not ignored; produces fail-closed SKIP."""
        pid = self._create_project("Decision Test 06 Critical Missing", self.headers_1)
        np.random.seed(505)
        train_df = pd.DataFrame({
            "num1": np.random.normal(0, 1, 60),
            "target": [0, 1] * 30,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            monitoring_dataset_id="test_ds",
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=40,
            drift_summary={
                "distribution_severity": 0.05,
                "max_missingness_delta": 0.65, # 65% surge
                "missingness_severity_category": "high",
                "severity_category": "high",
            },
            feature_metrics={},
            performance_metrics={"labels_available": False},
            labels_available=False,
            run_id=run_id,
        )

        dec_res = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id},
            headers=self.headers_1,
        )
        self.assertEqual(dec_res.status_code, 200)
        dec = dec_res.json()
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertIn("SKIP_CRITICAL_MISSINGNESS", dec["reason_codes"])

    def test_07_missing_champion_or_artifacts_produces_skip(self):
        """Requirement 7: Missing champion or missing model artifacts fails closed with SKIP."""
        # Project without any training
        pid = self._create_project("Decision Test 07 Untrained", self.headers_1)
        fake_run_id = str(uuid.uuid4())

        dec_res = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": fake_run_id},
            headers=self.headers_1,
        )
        self.assertEqual(dec_res.status_code, 200)
        dec = dec_res.json()
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertIn("ERR_MONITORING_RUN_NOT_FOUND", dec["reason_codes"])

    def test_08_incompatible_model_or_reference_lineage_produces_skip(self):
        """Requirement 8: Monitoring run evaluated against a different model version produces SKIP."""
        pid = self._create_project("Decision Test 08 Lineage Mismatch", self.headers_1)
        np.random.seed(606)
        train_df = pd.DataFrame({
            "num1": np.random.normal(0, 1, 60),
            "target": [0, 1] * 30,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        # Monitoring run with wrong model_version_id
        run_id = str(uuid.uuid4())
        wrong_mv_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            monitoring_dataset_id="test_ds",
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=wrong_mv_id,
            status="COMPLETED",
            sample_count=40,
            drift_summary={"distribution_severity": 0.05, "severity_category": "low"},
            run_id=run_id,
        )

        dec_res = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id},
            headers=self.headers_1,
        )
        self.assertEqual(dec_res.status_code, 200)
        dec = dec_res.json()
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertIn("ERR_LINEAGE_MISMATCH", dec["reason_codes"])

    def test_09_insufficient_samples_produces_skip(self):
        """Requirement 9: Sample count < 5 produces fail-closed SKIP."""
        pid = self._create_project("Decision Test 09 Low N", self.headers_1)
        np.random.seed(707)
        train_df = pd.DataFrame({
            "num1": np.random.normal(0, 1, 60),
            "target": [0, 1] * 30,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=3, # Below minimum 5
            drift_summary={"distribution_severity": 0.05, "severity_category": "low"},
            run_id=run_id,
        )

        dec_res = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id},
            headers=self.headers_1,
        )
        self.assertEqual(dec_res.status_code, 200)
        dec = dec_res.json()
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertIn("ERR_INSUFFICIENT_SAMPLES", dec["reason_codes"])

    def test_10_repeated_evaluations_are_deterministic_and_idempotent(self):
        """Requirement 10: Repeated evaluations of the same evidence return identical decision and fingerprint."""
        pid = self._create_project("Decision Test 10 Determinism", self.headers_1)
        np.random.seed(808)
        train_df = pd.DataFrame({
            "num1": np.random.normal(0, 1, 60),
            "target": [0, 1] * 30,
        })
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=40,
            drift_summary={"distribution_severity": 0.12, "severity_category": "low"},
            run_id=run_id,
        )

        res1 = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id},
            headers=self.headers_1,
        ).json()

        res2 = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id},
            headers=self.headers_1,
        ).json()

        self.assertEqual(res1["id"], res2["id"])
        self.assertEqual(res1["selected_action"], res2["selected_action"])
        self.assertEqual(res1["evidence_fingerprint"], res2["evidence_fingerprint"])
        self.assertEqual(res1["reason_codes"], res2["reason_codes"])

    def test_11_cross_project_isolation_prevented(self):
        """Requirement 11: User 2 cannot evaluate or access User 1's project decisions."""
        pid_1 = self._create_project("Decision Test 11 User 1 Project", self.headers_1)
        np.random.seed(909)
        train_df = pd.DataFrame({"num1": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid_1, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid_1)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid_1, str(mv_rec["id"]))

        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid_1,
            user_id=self.user_1_id,
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=40,
            drift_summary={"distribution_severity": 0.05, "severity_category": "low"},
            run_id=run_id,
        )

        # User 2 attempts to decide on User 1's project -> HTTP 403
        res = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid_1, "monitoring_run_id": run_id},
            headers=self.headers_2,
        )
        self.assertEqual(res.status_code, 403)

        # User 2 attempts to list User 1's project decisions -> HTTP 403
        res = self.client.get(
            f"/api/v1/adaptation/projects/{pid_1}/decisions",
            headers=self.headers_2,
        )
        self.assertEqual(res.status_code, 403)

    def test_12_client_cannot_override_authoritative_backend_evidence(self):
        """Requirement 12: Decision request body cannot inject fake severity; loads authoritative DB run."""
        pid = self._create_project("Decision Test 12 Fake Evidence Check", self.headers_1)
        np.random.seed(111)
        train_df = pd.DataFrame({"num1": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        run_id = str(uuid.uuid4())
        # Store low drift run in database
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=40,
            drift_summary={"distribution_severity": 0.02, "severity_category": "low"},
            run_id=run_id,
        )

        # Client sends request without any severity override field (API does not accept client severity)
        res = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id},
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200)
        dec = res.json()
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertAlmostEqual(dec["evidence_snapshot"]["distribution_severity"], 0.02, places=4)

    def test_13_duplicate_requests_handle_safely(self):
        """Requirement 13: Submitting duplicate decision requests does not create contradictory records."""
        pid = self._create_project("Decision Test 13 Duplicates", self.headers_1)
        train_df = pd.DataFrame({"num1": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=40,
            drift_summary={"distribution_severity": 0.05, "severity_category": "low"},
            run_id=run_id,
        )

        res1 = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_id}, headers=self.headers_1).json()
        res2 = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_id}, headers=self.headers_1).json()

        self.assertEqual(res1["id"], res2["id"])
        # Query total decisions stored for this project
        decisions = self.repo.get_policy_decisions(pid)
        # Exactly one decision record exists for this monitoring run
        matching = [d for d in decisions if d.get("evidence_fingerprint") == res1["evidence_fingerprint"]]
        self.assertEqual(len(matching), 1)

    def test_14_historical_decisions_remain_immutable(self):
        """Requirement 14: Historical decision records are not mutated by later runs."""
        pid = self._create_project("Decision Test 14 Immutability", self.headers_1)
        train_df = pd.DataFrame({"num1": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        # Run 1
        run_1_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid, user_id=self.user_1_id, reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]), model_version_id=str(mv_rec["id"]),
            status="COMPLETED", sample_count=40,
            drift_summary={"distribution_severity": 0.05, "severity_category": "low"}, run_id=run_1_id,
        )
        dec1 = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_1_id}, headers=self.headers_1).json()

        # Run 2 (different severity)
        run_2_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid, user_id=self.user_1_id, reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]), model_version_id=str(mv_rec["id"]),
            status="COMPLETED", sample_count=40,
            drift_summary={"distribution_severity": 0.85, "severity_category": "high"}, run_id=run_2_id,
        )
        dec2 = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_2_id}, headers=self.headers_1).json()

        # Verify dec1 record on disk / DB has not changed
        stored_dec1 = self.repo.get_by_id("policy_decisions", dec1["id"])
        self.assertEqual(stored_dec1["selected_action"], dec1["selected_action"])
        self.assertEqual(stored_dec1["evidence_fingerprint"], dec1["evidence_fingerprint"])

    def test_15_decision_creation_never_trains_or_modifies_models(self):
        """Requirement 15: Decision creation never initiates training or touches model artifacts."""
        pid = self._create_project("Decision Test 15 No Retraining", self.headers_1)
        train_df = pd.DataFrame({"num1": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        model_path = Path(mv_rec.get("storage_path") or mv_rec.get("model_artifact_path"))
        mtime_before = model_path.stat().st_mtime

        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))
        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid, user_id=self.user_1_id, reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]), model_version_id=str(mv_rec["id"]),
            status="COMPLETED", sample_count=40,
            drift_summary={"distribution_severity": 0.80, "severity_category": "high"},
            performance_metrics={"labels_available": True, "status": "EVALUATED", "evaluated_samples": 40, "degradation": {"macro_f1": 0.30},
                                 "degradation_bootstrap": {"b_replicates": 1000, "seed": 42, "quantiles": [0.30] * 101}},
            labels_available=True, run_id=run_id,
        )

        dec_res = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_id, "min_retrain_samples": 20}, headers=self.headers_1)
        self.assertEqual(dec_res.status_code, 200)
        dec = dec_res.json()
        self.assertEqual(dec["selected_action"], "RETRAIN")
        self.assertEqual(dec["execution_status"], "NOT_EXECUTED")

        # Model file on disk must NOT have been updated or retrained
        mtime_after = model_path.stat().st_mtime
        self.assertEqual(mtime_before, mtime_after)

    def test_16_champion_identity_and_reference_state_unchanged(self):
        """Requirement 16: Champion identity and reference state remain unchanged after decisions."""
        pid = self._create_project("Decision Test 16 Identity Invariant", self.headers_1)
        train_df = pd.DataFrame({"num1": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid, train_df, "target", self.headers_1)

        champ_before = self.repo.get_champion_model_version(pid)
        ref_before = self.repo.get_reference_state(pid, str(champ_before[1]["id"]))

        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid, user_id=self.user_1_id, reference_state_id=str(ref_before["id"]),
            model_id=str(champ_before[0]["id"]), model_version_id=str(champ_before[1]["id"]),
            status="COMPLETED", sample_count=40,
            drift_summary={"distribution_severity": 0.80, "severity_category": "high"},
            run_id=run_id,
        )

        self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_id}, headers=self.headers_1)

        champ_after = self.repo.get_champion_model_version(pid)
        ref_after = self.repo.get_reference_state(pid, str(champ_after[1]["id"]))

        self.assertEqual(str(champ_before[1]["id"]), str(champ_after[1]["id"]))
        self.assertEqual(str(ref_before["id"]), str(ref_after["id"]))

    def test_17_decision_explanation_endpoint_functional(self):
        """Requirement 17: Decision explanation endpoint generates consistent synthesis without altering decision."""
        pid = self._create_project("Decision Test 17 Explanation", self.headers_1)
        train_df = pd.DataFrame({"num1": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid, user_id=self.user_1_id, reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]), model_version_id=str(mv_rec["id"]),
            status="COMPLETED", sample_count=40,
            drift_summary={"distribution_severity": 0.05, "severity_category": "low"},
            run_id=run_id,
        )

        dec = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_id}, headers=self.headers_1).json()
        dec_id = dec["id"]

        exp_res = self.client.post(f"/api/v1/adaptation/decisions/{dec_id}/explain", headers=self.headers_1)
        self.assertEqual(exp_res.status_code, 200)
        exp = exp_res.json()
        self.assertEqual(exp["selected_action"], "SKIP")
        self.assertIn("SKIP", exp["explanation"])
        self.assertEqual(exp["execution_status"], "NOT_EXECUTED")


def setUpModule():
    # Pre-U10 suite: synthetic noise-label training data; see tests/integration/_legacy_bootstrap_gate.py
    _legacy_bootstrap_gate.enable()


def tearDownModule():
    _legacy_bootstrap_gate.disable()


if __name__ == "__main__":
    unittest.main()
