"""AMDA Stage 4.3.2: Emergency Promotion Authorization Gate Integration Tests.

Verifies:
1. Passing legacy validation rejected (missing policy provenance).
2. Missing policy version rejected (POLICY_APPROVAL_PENDING).
3. Unknown policy version rejected (POLICY_APPROVAL_PENDING).
4. Provisional policy (+0.0100 Macro-F1 heuristic) rejected from promotion (POLICY_APPROVAL_PENDING).
5. Unapproved policy rejected (POLICY_APPROVAL_PENDING).
6. Approved policy with mismatched fingerprint rejected (STALE_EVIDENCE_ERROR, 409 Conflict).
7. Approved policy with mismatched incumbent rejected (STALE_CHAMPION_ERROR, 409 Conflict).
8. Approved policy with correct candidate, project, incumbent, and fingerprint accepted by gate and successfully promoted.
9. Unauthorized users remain unable to promote (HTTP 403 Forbidden).
10. Existing rollback behavior remains completely unchanged.
11. Server-side evaluation policy approval endpoint enforces RBAC and rejects unknown/provisional policies.
"""

from __future__ import annotations
import os
import uuid
import unittest
from pathlib import Path
from typing import Dict, Any, Optional

import joblib
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from sklearn.tree import DecisionTreeClassifier

from amda.api.app import app
from amda.api.security import create_access_token
from amda.persistence.repository import AMDARepository
from amda.models.registry import ModelRegistry
from amda.agents.automl_tools import TabularPreprocessor
from amda.services.candidate_evaluation_policy import MultiMetricPolicyConfig


class TestStage432EmergencyGate(unittest.TestCase):
    """Test suite for Stage 4.3.2 Emergency Promotion Authorization Gate."""

    @classmethod
    def setUpClass(cls):
        import os
        os.environ["AMDA_PERSISTENCE_MODE"] = "local_memory"
        from amda.persistence.repository import repo as global_repo
        global_repo.mode = "local_memory"
        global_repo.client = None
        cls.client = TestClient(app)
        cls.repo = AMDARepository(mode="local_memory")
        cls.registry = ModelRegistry()

        cls.user_admin_id = str(uuid.uuid4())
        cls.token_admin = create_access_token(
            user_id=cls.user_admin_id,
            email="admin_lead@example.com",
            display_name="Admin Lead",
            role="user",
        )
        cls.headers_admin = {"Authorization": f"Bearer {cls.token_admin}"}

        cls.user_viewer_id = str(uuid.uuid4())
        cls.token_viewer = create_access_token(
            user_id=cls.user_viewer_id,
            email="viewer_user@example.com",
            display_name="Viewer User",
            role="user",
        )
        cls.headers_viewer = {"Authorization": f"Bearer {cls.token_viewer}"}

        cls.user_tenant2_id = str(uuid.uuid4())
        cls.token_tenant2 = create_access_token(
            user_id=cls.user_tenant2_id,
            email="external@example.com",
            display_name="External User",
            role="user",
        )
        cls.headers_tenant2 = {"Authorization": f"Bearer {cls.token_tenant2}"}

    def _setup_test_project_and_champion(self):
        """Creates a test project with an active incumbent champion and on-disk artifacts."""
        p_res = self.repo.create_project(
            name=f"Gate_Test_Project_{uuid.uuid4().hex[:6]}",
            owner_id=self.user_admin_id,
            description="Testing Emergency Gate",
        )
        project_id = str(p_res["id"])

        # Also add viewer to project
        self.repo.insert(
            "project_members",
            {
                "id": str(uuid.uuid4()),
                "project_id": project_id,
                "user_id": self.user_viewer_id,
                "role": "viewer",
            },
        )

        dataset_id = str(uuid.uuid4())
        m_res = self.repo.register_model(
            project_id=project_id,
            dataset_id=dataset_id,
            name="incumbent_classifier",
            task_type="binary_classification",
        )
        model_id = str(m_res["id"])

        art_dir = Path(f"artifacts/models/{project_id}/incumbent_classifier/v1")
        art_dir.mkdir(parents=True, exist_ok=True)
        art_path = str(art_dir / "model.joblib")
        prep_path = str(art_dir / "preprocessor.joblib")

        df_dummy = pd.DataFrame({"feature_1": [1.0, 2.0, 3.0, 4.0], "feature_2": [2.0, 3.0, 1.0, 5.0]})
        y_dummy = np.array([0, 1, 0, 1])
        prep = TabularPreprocessor(num_cols=["feature_1", "feature_2"], cat_cols=[])
        prep.fit(df_dummy)
        X_prep = prep.transform(df_dummy)
        sk_model = DecisionTreeClassifier(random_state=42)
        sk_model.fit(X_prep, y_dummy)

        joblib.dump(sk_model, art_path)
        joblib.dump(prep, prep_path)

        mv_res = self.repo.create_model_version(
            model_id=model_id,
            version_number=1,
            algorithm="decision_tree",
            storage_path=art_path,
            is_champion=True,
            status="active",
            project_id=project_id,
            metrics={"macro_f1": 0.8500, "accuracy": 0.8500},
        )
        champ_id = str(mv_res["id"])

        return project_id, model_id, champ_id

    def _create_candidate_with_policy(
        self,
        project_id: str,
        model_id: str,
        champion_id: str,
        policy_version: Optional[str] = None,
        approve_policy_for_project: bool = False,
        fingerprint_override: Optional[str] = None,
        baseline_override: Optional[str] = None,
    ):
        """Creates a candidate model with specified policy provenance and approval status."""
        art_dir = Path(f"artifacts/models/{project_id}/incumbent_classifier/v2")
        art_dir.mkdir(parents=True, exist_ok=True)
        art_path = str(art_dir / "model.joblib")
        prep_path = str(art_dir / "preprocessor.joblib")

        df_dummy = pd.DataFrame({"feature_1": [1.0, 2.0, 3.0, 4.0], "feature_2": [2.0, 3.0, 1.0, 5.0]})
        y_dummy = np.array([0, 1, 0, 1])
        prep = TabularPreprocessor(num_cols=["feature_1", "feature_2"], cat_cols=[])
        prep.fit(df_dummy)
        X_prep = prep.transform(df_dummy)
        sk_model = DecisionTreeClassifier(random_state=99)
        sk_model.fit(X_prep, y_dummy)

        joblib.dump(sk_model, art_path)
        joblib.dump(prep, prep_path)

        cand_ver = self.repo.create_model_version(
            model_id=model_id,
            version_number=2,
            algorithm="decision_tree",
            storage_path=art_path,
            is_champion=False,
            status="candidate",
            project_id=project_id,
            metrics={"macro_f1": 0.9200, "accuracy": 0.9200},
        )
        cand_id = str(cand_ver["id"])

        evidence_fp = fingerprint_override or f"fp_evidence_{uuid.uuid4().hex}"
        exec_id = f"exec_{uuid.uuid4().hex}"

        # Adaptation execution record
        self.repo.create_adaptation_execution(
            project_id=project_id,
            decision_id=f"dec_{uuid.uuid4().hex}",
            action_type="RETRAIN",
            status="SUCCEEDED",
            evidence_fingerprint=evidence_fp,
            execution_id=exec_id,
        )

        # Baseline metrics dictionary
        baseline_metrics: Dict[str, Any] = {"macro_f1": 0.8500}
        if policy_version is not None:
            baseline_metrics["evaluation_policy_version"] = policy_version
            if policy_version == "multi_metric_v1":
                baseline_metrics["policy_content_hash"] = MultiMetricPolicyConfig().content_hash()

        # Candidate validation record
        self.repo.store_candidate_validation(
            execution_id=exec_id,
            candidate_model_version_id=cand_id,
            baseline_model_version_id=baseline_override or champion_id,
            candidate_score=0.9200,
            incumbent_score=0.8500,
            gain=0.0700,
            passed=True,
            margin_threshold=0.0100,
            rejection_reasons=[],
            candidate_metrics={"macro_f1": 0.9200},
            baseline_metrics=baseline_metrics,
        )

        if approve_policy_for_project and policy_version:
            p_rec = self.repo.get_by_id("projects", project_id)
            if p_rec:
                meta = dict(p_rec.get("metadata") or {})
                app_list = list(meta.get("approved_evaluation_policy_versions") or [])
                if policy_version not in app_list:
                    app_list.append(policy_version)
                meta["approved_evaluation_policy_versions"] = app_list
                if policy_version == "multi_metric_v1":
                    canon_hash = MultiMetricPolicyConfig().content_hash()
                    meta["approved_policy_fingerprints"] = {policy_version: [canon_hash]}
                    self.repo.store_policy_approval(
                        project_id=project_id,
                        policy_version=policy_version,
                        policy_content_hash=canon_hash,
                        approved_by=self.user_admin_id,
                        status="approved",
                    )
                self.repo.update("projects", project_id, {"metadata": meta})

        return cand_id, evidence_fp, exec_id

    # --------------------------------------------------------------------------
    # Test 1: Passing Legacy Validation Rejected
    # --------------------------------------------------------------------------
    def test_01_passing_legacy_validation_rejected(self):
        project_id, model_id, champ_id = self._setup_test_project_and_champion()
        cand_id, fp, _ = self._create_candidate_with_policy(
            project_id, model_id, champ_id, policy_version=None
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": champ_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Promoting legacy passing candidate",
            },
            headers=self.headers_admin,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("POLICY_APPROVAL_PENDING", res.json()["detail"])
        self.assertIn("Legacy validation record lacks evaluation policy version provenance", res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 2: Missing / Empty Policy Version Rejected
    # --------------------------------------------------------------------------
    def test_02_missing_policy_version_rejected(self):
        project_id, model_id, champ_id = self._setup_test_project_and_champion()
        cand_id, fp, _ = self._create_candidate_with_policy(
            project_id, model_id, champ_id, policy_version=""
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": champ_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Promoting empty policy candidate",
            },
            headers=self.headers_admin,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("POLICY_APPROVAL_PENDING", res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 3: Unknown Policy Version Rejected
    # --------------------------------------------------------------------------
    def test_03_unknown_policy_version_rejected(self):
        project_id, model_id, champ_id = self._setup_test_project_and_champion()
        cand_id, fp, _ = self._create_candidate_with_policy(
            project_id, model_id, champ_id, policy_version="unregistered_custom_v99"
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": champ_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Promoting unknown policy candidate",
            },
            headers=self.headers_admin,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("POLICY_APPROVAL_PENDING", res.json()["detail"])
        self.assertIn("Unknown evaluation policy version 'unregistered_custom_v99'", res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 4: Provisional Heuristic Policy Rejected (+0.0100 Macro-F1 cannot promote)
    # --------------------------------------------------------------------------
    def test_04_provisional_heuristic_policy_rejected(self):
        project_id, model_id, champ_id = self._setup_test_project_and_champion()
        cand_id, fp, _ = self._create_candidate_with_policy(
            project_id, model_id, champ_id, policy_version="provisional_macro_f1_v1"
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": champ_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Promoting provisional candidate",
            },
            headers=self.headers_admin,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("POLICY_APPROVAL_PENDING", res.json()["detail"])
        self.assertIn("is provisional (+0.0100 Macro-F1 heuristic)", res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 5: Unapproved Policy Rejected
    # --------------------------------------------------------------------------
    def test_05_unapproved_policy_rejected(self):
        project_id, model_id, champ_id = self._setup_test_project_and_champion()
        cand_id, fp, _ = self._create_candidate_with_policy(
            project_id, model_id, champ_id, policy_version="multi_metric_v1", approve_policy_for_project=False
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": champ_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Promoting candidate without project approval",
            },
            headers=self.headers_admin,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("POLICY_APPROVAL_PENDING", res.json()["detail"])
        self.assertIn("has not been approved for project", res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 6: Approved Policy with Mismatched Evidence Fingerprint Rejected
    # --------------------------------------------------------------------------
    def test_06_approved_policy_with_mismatched_fingerprint_rejected(self):
        project_id, model_id, champ_id = self._setup_test_project_and_champion()
        cand_id, fp, _ = self._create_candidate_with_policy(
            project_id, model_id, champ_id, policy_version="multi_metric_v1", approve_policy_for_project=True
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": champ_id,
                "expected_evidence_fingerprint": "stale_tampered_fingerprint_123",
                "promotion_reason": "Promoting with stale evidence",
            },
            headers=self.headers_admin,
        )
        self.assertEqual(res.status_code, 409)
        self.assertIn("STALE_EVIDENCE_ERROR", res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 7: Approved Policy with Mismatched Incumbent Rejected
    # --------------------------------------------------------------------------
    def test_07_approved_policy_with_mismatched_incumbent_rejected(self):
        project_id, model_id, champ_id = self._setup_test_project_and_champion()
        stale_champ_id = str(uuid.uuid4())
        cand_id, fp, _ = self._create_candidate_with_policy(
            project_id,
            model_id,
            champ_id,
            policy_version="multi_metric_v1",
            approve_policy_for_project=True,
            baseline_override=stale_champ_id,
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": champ_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Promoting against mismatched incumbent",
            },
            headers=self.headers_admin,
        )
        self.assertEqual(res.status_code, 409)
        self.assertIn("STALE_CHAMPION_ERROR", res.json()["detail"])
        self.assertIn("which does not match expected current champion", res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 8: Approved Policy with Correct Binding Promotes Successfully
    # --------------------------------------------------------------------------
    def test_08_approved_policy_promotes_successfully(self):
        project_id, model_id, champ_id = self._setup_test_project_and_champion()
        cand_id, fp, _ = self._create_candidate_with_policy(
            project_id, model_id, champ_id, policy_version="multi_metric_v1", approve_policy_for_project=True
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": champ_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Authorizing promotion under calibrated multi_metric_v1 policy",
            },
            headers=self.headers_admin,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertEqual(data["status"], "SUCCESS")
        self.assertEqual(data["action_type"], "PROMOTION")
        self.assertEqual(data["new_champion_version_id"], cand_id)
        self.assertEqual(data["prior_champion_version_id"], champ_id)

        # Confirm DB state reflects exact-one champion invariant
        new_champ = self.repo.get_champion_model_version(project_id)
        self.assertIsNotNone(new_champ)
        self.assertEqual(str(new_champ[1]["id"]), cand_id)

    # --------------------------------------------------------------------------
    # Test 9: Unauthorized Users Prohibited from Promoting
    # --------------------------------------------------------------------------
    def test_09_unauthorized_users_prohibited(self):
        project_id, model_id, champ_id = self._setup_test_project_and_champion()
        cand_id, fp, _ = self._create_candidate_with_policy(
            project_id, model_id, champ_id, policy_version="multi_metric_v1", approve_policy_for_project=True
        )

        payload = {
            "project_id": project_id,
            "candidate_model_version_id": cand_id,
            "expected_current_champion_version_id": champ_id,
            "expected_evidence_fingerprint": fp,
            "promotion_reason": "Attempt unauthorized promotion",
        }

        # Viewer role fails (HTTP 403)
        res_v = self.client.post("/api/v1/adaptation/models/promote", json=payload, headers=self.headers_viewer)
        self.assertEqual(res_v.status_code, 403)

        # External tenant fails (HTTP 403)
        res_t2 = self.client.post("/api/v1/adaptation/models/promote", json=payload, headers=self.headers_tenant2)
        self.assertEqual(res_t2.status_code, 403)

    # --------------------------------------------------------------------------
    # Test 10: Existing Rollback Behavior Remains Completely Intact
    # --------------------------------------------------------------------------
    def test_10_rollback_behavior_intact(self):
        project_id, model_id, champ_id = self._setup_test_project_and_champion()
        # Promote candidate to v2
        cand_id, fp, _ = self._create_candidate_with_policy(
            project_id, model_id, champ_id, policy_version="multi_metric_v1", approve_policy_for_project=True
        )
        p_res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": champ_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Initial promotion",
            },
            headers=self.headers_admin,
        )
        self.assertEqual(p_res.status_code, 200)

        # 1. Rollback to original champion (v1) succeeds
        rb_res = self.client.post(
            "/api/v1/adaptation/models/rollback",
            json={
                "project_id": project_id,
                "target_model_version_id": champ_id,
                "expected_current_champion_version_id": cand_id,
                "rollback_reason": "Rollback due to downstream issue",
            },
            headers=self.headers_admin,
        )
        self.assertEqual(rb_res.status_code, 200)
        self.assertEqual(rb_res.json()["action_type"], "ROLLBACK")

        # 2. Self-rollback fails
        self_res = self.client.post(
            "/api/v1/adaptation/models/rollback",
            json={
                "project_id": project_id,
                "target_model_version_id": champ_id,
                "expected_current_champion_version_id": champ_id,
                "rollback_reason": "Attempting self rollback",
            },
            headers=self.headers_admin,
        )
        self.assertEqual(self_res.status_code, 400)
        self.assertIn("CANNOT_ROLLBACK_TO_CURRENT_CHAMPION", self_res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 11: Server-Side Policy Approval API Endpoint
    # --------------------------------------------------------------------------
    def test_11_server_side_policy_approval_endpoint(self):
        project_id, _, _ = self._setup_test_project_and_champion()

        # 1. Admin authorizes registered policy
        res_auth = self.client.post(
            f"/api/v1/adaptation/projects/{project_id}/policies/approve",
            json={"policy_version": "multi_metric_v1"},
            headers=self.headers_admin,
        )
        self.assertEqual(res_auth.status_code, 200)
        self.assertEqual(res_auth.json()["status"], "SUCCESS")
        self.assertIn("multi_metric_v1", res_auth.json()["approved_policies"])

        # 2. Admin cannot approve unknown policy
        res_unk = self.client.post(
            f"/api/v1/adaptation/projects/{project_id}/policies/approve",
            json={"policy_version": "nonexistent_policy_v99"},
            headers=self.headers_admin,
        )
        self.assertEqual(res_unk.status_code, 400)
        self.assertIn("UNKNOWN_POLICY_VERSION", res_unk.json()["detail"])

        # 3. Admin cannot approve provisional policy for production promotion
        res_prov = self.client.post(
            f"/api/v1/adaptation/projects/{project_id}/policies/approve",
            json={"policy_version": "provisional_macro_f1_v1"},
            headers=self.headers_admin,
        )
        self.assertEqual(res_prov.status_code, 400)
        self.assertIn("PROVISIONAL_POLICY_CANNOT_BE_APPROVED", res_prov.json()["detail"])

        # 4. Viewer cannot approve policies
        res_view = self.client.post(
            f"/api/v1/adaptation/projects/{project_id}/policies/approve",
            json={"policy_version": "multi_metric_v1"},
            headers=self.headers_viewer,
        )
        self.assertEqual(res_view.status_code, 403)


if __name__ == "__main__":
    unittest.main()
