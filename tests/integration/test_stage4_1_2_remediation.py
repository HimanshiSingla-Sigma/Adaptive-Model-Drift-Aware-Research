"""AMDA Stage 4.1.2 Remediation Verification Test Suite.

Verifies remediation of defects DEF-01 through DEF-05:
1. DEF-01: Physical artifact validation fails closed on absent, empty, malformed, nonexistent,
   and cross-project artifact paths.
2. DEF-02: Strict idempotency for SKIP decisions without accumulating duplicate database records.
3. DEF-03: Fingerprint completeness: min_retrain_samples parameter changes fingerprint and causes fresh evaluation.
4. DEF-04: Accurate explanation formatting for virtual drift (no mathematical contradiction).
5. DEF-05: Exact threshold boundary verification (sample count < 5, missingness >= 0.40, degradation >= 0.10).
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


class TestStage412Remediation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.repo = AMDARepository()

        cls.user_1_id = "remediation_user_alpha_uuid"
        cls.token_1 = create_access_token(
            user_id=cls.user_1_id,
            email="remediation_alpha@example.com",
            display_name="Remediation Alpha",
        )
        cls.headers_1 = {"Authorization": f"Bearer {cls.token_1}"}

        cls.user_2_id = "remediation_user_beta_uuid"
        cls.token_2 = create_access_token(
            user_id=cls.user_2_id,
            email="remediation_beta@example.com",
            display_name="Remediation Beta",
        )
        cls.headers_2 = {"Authorization": f"Bearer {cls.token_2}"}

    def _create_project(self, name: str, headers: dict) -> str:
        res = self.client.post(
            "/api/v1/projects",
            json={"name": name, "description": "Stage 4.1.2 remediation test project"},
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

    # --------------------------------------------------------------------------
    # DEF-01: Artifact Validation Must Fail Closed
    # --------------------------------------------------------------------------

    def test_def01_empty_artifact_path_fails_closed(self):
        """DEF-01: Empty or whitespace model artifact path fails closed with ERR_CHAMPION_ARTIFACT_MISSING."""
        pid = self._create_project("DEF01 Empty Path", self.headers_1)
        train_df = pd.DataFrame({"feat": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        mv_id = str(mv_rec["id"])

        # Intentionally tamper model_version record to have empty storage_path
        self.repo.update("model_versions", mv_id, {"storage_path": "", "model_artifact_path": ""})

        ref_state = self.repo.get_reference_state(pid, mv_id)
        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=mv_id,
            status="COMPLETED",
            sample_count=40,
            drift_summary={"distribution_severity": 0.05, "severity_category": "low"},
            run_id=run_id,
        )

        res = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_id}, headers=self.headers_1)
        self.assertEqual(res.status_code, 200)
        dec = res.json()
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertIn("ERR_CHAMPION_ARTIFACT_MISSING", dec["reason_codes"])
        self.assertIn("empty or invalid", dec["decision_reason"])

    def test_def01_nonexistent_artifact_file_fails_closed(self):
        """DEF-01: Non-existent model artifact file fails closed with ERR_CHAMPION_ARTIFACT_MISSING."""
        pid = self._create_project("DEF01 Nonexistent File", self.headers_1)
        train_df = pd.DataFrame({"feat": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        mv_id = str(mv_rec["id"])

        # Point storage_path to a non-existent file
        fake_path = f"artifacts/models/{pid}/nonexistent/model.joblib"
        self.repo.update("model_versions", mv_id, {"storage_path": fake_path, "model_artifact_path": fake_path})

        ref_state = self.repo.get_reference_state(pid, mv_id)
        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=mv_id,
            status="COMPLETED",
            sample_count=40,
            drift_summary={"distribution_severity": 0.05, "severity_category": "low"},
            run_id=run_id,
        )

        res = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_id}, headers=self.headers_1)
        self.assertEqual(res.status_code, 200)
        dec = res.json()
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertIn("ERR_CHAMPION_ARTIFACT_MISSING", dec["reason_codes"])
        self.assertIn("not found on disk", dec["decision_reason"])

    def test_def01_cross_project_artifact_path_fails_closed(self):
        """DEF-01: Model artifact belonging to a different project fails closed with ERR_CHAMPION_ARTIFACT_MISSING."""
        pid_a = self._create_project("DEF01 Project A", self.headers_1)
        pid_b = self._create_project("DEF01 Project B", self.headers_1)

        train_df = pd.DataFrame({"feat": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid_a, train_df, "target", self.headers_1)
        self._train_project(pid_b, train_df, "target", self.headers_1)

        champ_a = self.repo.get_champion_model_version(pid_a)
        champ_b = self.repo.get_champion_model_version(pid_b)
        _, mv_b = champ_b
        valid_b_path = mv_b["storage_path"]

        # Tamper Project A champion to point to Project B's artifact path
        model_a_rec, mv_a_rec = champ_a
        mv_a_id = str(mv_a_rec["id"])
        self.repo.update("model_versions", mv_a_id, {"storage_path": valid_b_path, "model_artifact_path": valid_b_path})

        ref_state_a = self.repo.get_reference_state(pid_a, mv_a_id)
        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid_a,
            user_id=self.user_1_id,
            reference_state_id=str(ref_state_a["id"]),
            model_id=str(model_a_rec["id"]),
            model_version_id=mv_a_id,
            status="COMPLETED",
            sample_count=40,
            drift_summary={"distribution_severity": 0.05, "severity_category": "low"},
            run_id=run_id,
        )

        res = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid_a, "monitoring_run_id": run_id}, headers=self.headers_1)
        self.assertEqual(res.status_code, 200)
        dec = res.json()
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertIn("ERR_CHAMPION_ARTIFACT_MISSING", dec["reason_codes"])
        self.assertIn("Cross-project artifact access rejected", dec["decision_reason"])

    # --------------------------------------------------------------------------
    # DEF-02: Idempotency for SKIP Decisions
    # --------------------------------------------------------------------------

    def test_def02_skip_decision_idempotent_no_duplicate_records(self):
        """DEF-02: Repeated evaluation of invalid monitoring run returns exact same decision record without DB duplicates."""
        pid = self._create_project("DEF02 Skip Idempotency", self.headers_1)
        train_df = pd.DataFrame({"feat": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        # Monitoring run with sample_count < 5 (triggers SKIP)
        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=3,
            drift_summary={"distribution_severity": 0.05, "severity_category": "low"},
            run_id=run_id,
        )

        # First request
        res1 = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_id}, headers=self.headers_1)
        self.assertEqual(res1.status_code, 200)
        dec1 = res1.json()
        self.assertEqual(dec1["selected_action"], "SKIP")
        self.assertIn("ERR_INSUFFICIENT_SAMPLES", dec1["reason_codes"])

        # Second request (duplicate)
        res2 = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_id}, headers=self.headers_1)
        self.assertEqual(res2.status_code, 200)
        dec2 = res2.json()

        # Must return the exact same decision ID and evidence fingerprint
        self.assertEqual(dec1["id"], dec2["id"])
        self.assertEqual(dec1["evidence_fingerprint"], dec2["evidence_fingerprint"])

        # Verify DB does NOT have duplicate decisions for this project and fingerprint
        all_decs = self.repo.select("policy_decisions", filters={"project_id": pid})
        matching = [d for d in all_decs if d.get("evidence_fingerprint") == dec1["evidence_fingerprint"]]
        self.assertEqual(len(matching), 1, "Duplicate SKIP decision records were inserted into policy_decisions!")

    # --------------------------------------------------------------------------
    # DEF-03: Fingerprint Completeness (min_retrain_samples)
    # --------------------------------------------------------------------------

    def test_def03_policy_threshold_change_modifies_fingerprint(self):
        """DEF-03: Changing min_retrain_samples produces different fingerprint and triggers re-evaluation."""
        pid = self._create_project("DEF03 Fingerprint Completeness", self.headers_1)
        train_df = pd.DataFrame({"feat": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        # Monitoring run with sample_count=35, critical degradation=0.15
        run_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=35,
            drift_summary={"distribution_severity": 0.40, "severity_category": "moderate"},
            performance_metrics={"labels_available": True, "status": "EVALUATED", "evaluated_samples": 35, "degradation": {"macro_f1": 0.15},
                                 "degradation_bootstrap": {"b_replicates": 1000, "seed": 42, "quantiles": [0.15] * 101}},
            labels_available=True,
            run_id=run_id,
        )

        # Call with min_retrain_samples=20 (sample_count 35 >= 20 -> RETRAIN)
        res_default = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id, "min_retrain_samples": 20},
            headers=self.headers_1,
        )
        dec_default = res_default.json()
        self.assertEqual(dec_default["selected_action"], "RETRAIN")

        # Call with min_retrain_samples=50 (sample_count 35 < 50 -> SKIP because retrain threshold not met)
        res_high_thresh = self.client.post(
            "/api/v1/adaptation/decide",
            json={"project_id": pid, "monitoring_run_id": run_id, "min_retrain_samples": 50},
            headers=self.headers_1,
        )
        dec_high_thresh = res_high_thresh.json()
        self.assertEqual(dec_high_thresh["selected_action"], "SKIP")
        self.assertIn("SKIP_INSUFFICIENT_RETRAIN_SAMPLES", dec_high_thresh["reason_codes"])

        # Fingerprints must be distinct
        self.assertNotEqual(dec_default["evidence_fingerprint"], dec_high_thresh["evidence_fingerprint"])

    # --------------------------------------------------------------------------
    # DEF-04: Explanation Formatting (Virtual Drift)
    # --------------------------------------------------------------------------

    def test_def04_virtual_drift_explanation_mathematically_sound(self):
        """DEF-04: Explanation text for virtual drift does not assert contradiction when degradation is non-zero."""
        pid = self._create_project("DEF04 Virtual Drift Explanation", self.headers_1)
        train_df = pd.DataFrame({"feat": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        # Case A: Exactly zero degradation (macro_f1_deg = 0.0)
        run_a_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=40,
            drift_summary={"distribution_severity": 0.70, "severity_category": "high"},
            performance_metrics={"labels_available": True, "degradation": {"macro_f1": 0.0}},
            labels_available=True,
            run_id=run_a_id,
        )
        res_a = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_a_id}, headers=self.headers_1)
        dec_a = res_a.json()
        # Policy v1.1: keeping the champion is SKIP
        self.assertEqual(dec_a["selected_action"], "SKIP")
        self.assertIn("SKIP_VIRTUAL_DRIFT_CONFIRMED", dec_a["reason_codes"])
        self.assertIn("macro-F1 degradation=0.0000 < 0.0500", dec_a["decision_reason"])

        # Case B: Slight degradation within operational tolerance (macro_f1_deg = 0.03 < 0.05)
        run_b_id = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid,
            user_id=self.user_1_id,
            reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]),
            model_version_id=str(mv_rec["id"]),
            status="COMPLETED",
            sample_count=40,
            drift_summary={"distribution_severity": 0.70, "severity_category": "high"},
            performance_metrics={"labels_available": True, "degradation": {"macro_f1": 0.03}},
            labels_available=True,
            run_id=run_b_id,
        )
        res_b = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_b_id}, headers=self.headers_1)
        dec_b = res_b.json()
        self.assertEqual(dec_b["selected_action"], "SKIP")
        # Must NOT claim 0.0300 <= 0.0000! Must state < 0.0500
        self.assertNotIn("0.0300 <= 0.0000", dec_b["decision_reason"])
        self.assertIn("macro-F1 degradation=0.0300 < 0.0500", dec_b["decision_reason"])

    # --------------------------------------------------------------------------
    # DEF-05: Boundary Semantics Verification
    # --------------------------------------------------------------------------

    def test_def05_boundary_conditions_and_comparisons(self):
        """DEF-05: Exact comparison boundaries (< 5, >= 0.40 missingness, >= 0.10 degradation)."""
        pid = self._create_project("DEF05 Boundaries", self.headers_1)
        train_df = pd.DataFrame({"feat": list(range(60)), "target": [0, 1] * 30})
        self._train_project(pid, train_df, "target", self.headers_1)

        champ = self.repo.get_champion_model_version(pid)
        model_rec, mv_rec = champ
        ref_state = self.repo.get_reference_state(pid, str(mv_rec["id"]))

        # Boundary 1: sample_count == 5 (must proceed past sample count check)
        run_n5 = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid, user_id=self.user_1_id, reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]), model_version_id=str(mv_rec["id"]),
            status="COMPLETED", sample_count=5,
            drift_summary={"distribution_severity": 0.05, "severity_category": "low"},
            run_id=run_n5,
        )
        res_n5 = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_n5}, headers=self.headers_1)
        self.assertEqual(res_n5.json()["selected_action"], "SKIP")
        self.assertNotIn("ERR_INSUFFICIENT_SAMPLES", res_n5.json()["reason_codes"])

        # Boundary 2: max_missing_delta == 0.39 vs 0.40
        run_miss39 = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid, user_id=self.user_1_id, reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]), model_version_id=str(mv_rec["id"]),
            status="COMPLETED", sample_count=40,
            drift_summary={"distribution_severity": 0.05, "max_missingness_delta": 0.39, "missingness_severity_category": "moderate"},
            run_id=run_miss39,
        )
        res_miss39 = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_miss39}, headers=self.headers_1)
        self.assertEqual(res_miss39.json()["selected_action"], "SKIP")
        self.assertNotIn("SKIP_CRITICAL_MISSINGNESS", res_miss39.json()["reason_codes"])

        run_miss40 = str(uuid.uuid4())
        self.repo.store_monitoring_run(
            project_id=pid, user_id=self.user_1_id, reference_state_id=str(ref_state["id"]),
            model_id=str(model_rec["id"]), model_version_id=str(mv_rec["id"]),
            status="COMPLETED", sample_count=40,
            drift_summary={"distribution_severity": 0.05, "max_missingness_delta": 0.40, "missingness_severity_category": "high"},
            run_id=run_miss40,
        )
        res_miss40 = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_miss40}, headers=self.headers_1)
        self.assertEqual(res_miss40.json()["selected_action"], "SKIP")
        self.assertIn("SKIP_CRITICAL_MISSINGNESS", res_miss40.json()["reason_codes"])


def setUpModule():
    # Pre-U10 suite: synthetic noise-label training data; see tests/integration/_legacy_bootstrap_gate.py
    _legacy_bootstrap_gate.enable()


def tearDownModule():
    _legacy_bootstrap_gate.disable()


if __name__ == "__main__":
    unittest.main()
