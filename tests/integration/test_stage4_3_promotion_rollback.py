"""Integration Tests for AMDA Stage 4.3 Safe Champion Promotion and Rollback Workflow.

Verifies:
1. Explicit authorized promotion with passing validation gate.
2. Rejection of unvalidated or rejected candidates.
3. Stale evidence fingerprint protection.
4. Stale champion version protection.
5. Optimistic concurrency (CAS) racing protection between competing promotions.
6. Pre-flight artifact smoke validation (corrupted model/preprocessor fails closed).
7. Safe rollback to previously active champion.
8. Rejection of rollback targeting current champion (self-rollback prevention).
9. Rejection of rollback to rejected candidate models.
10. Rejection of rollback when target artifacts are corrupted.
11. Cross-tenant isolation and RBAC authorization (viewer/unauthorized rejected).
12. Immutable champion promotions audit lineage.
"""

from __future__ import annotations
import os
import uuid
import json
import shutil
import unittest
from pathlib import Path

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


class TestStage43PromotionRollback(unittest.TestCase):
    """Test suite for Safe Champion Promotion and Rollback."""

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

        cls.user_1_id = str(uuid.uuid4())
        cls.token_1 = create_access_token(
            user_id=cls.user_1_id,
            email="lead_mlops@example.com",
            display_name="Tenant One",
            role="user",
        )
        cls.headers_1 = {"Authorization": f"Bearer {cls.token_1}"}

        cls.user_2_id = str(uuid.uuid4())
        cls.token_2 = create_access_token(
            user_id=cls.user_2_id,
            email="external@example.com",
            display_name="External User",
            role="user",
        )
        cls.headers_tenant_2 = {"Authorization": f"Bearer {cls.token_2}"}

        cls.user_3_id = str(uuid.uuid4())
        cls.token_3 = create_access_token(
            user_id=cls.user_3_id,
            email="viewer@example.com",
            display_name="Viewer User",
            role="user",
        )
        cls.headers_viewer = {"Authorization": f"Bearer {cls.token_3}"}

    def setUp(self):
        pass

    def _setup_test_project_and_champion(
        self,
        project_name: str = "Test_Promotion_Project",
    ):
        """Creates an authorized project and seeds an active incumbent champion model with valid on-disk artifacts."""
        p_res = self.repo.create_project(
            name=f"{project_name}_{uuid.uuid4().hex[:6]}",
            owner_id=self.user_1_id,
            description="Promotion and rollback integration test",
        )
        project_id = str(p_res["id"])

        # Models & initial champion version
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

        # Fit simple model and preprocessor on dummy tabular data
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
        mv_id = str(mv_res["id"])

        return project_id, model_id, mv_id

    def _create_candidate_model_version(
        self,
        project_id: str,
        model_id: str,
        version_number: int = 2,
        passed_validation: bool = True,
        gain: float = 0.0500,
        status: str = "candidate",
        incumbent_id: Optional[str] = None,
        policy_version: Optional[str] = "multi_metric_v1",
        approve_policy: bool = True,
    ):
        """Creates a candidate model version with artifacts and validation record."""
        art_dir = Path(f"artifacts/models/{project_id}/incumbent_classifier/v{version_number}")
        art_dir.mkdir(parents=True, exist_ok=True)
        art_path = str(art_dir / "model.joblib")
        prep_path = str(art_dir / "preprocessor.joblib")

        df_dummy = pd.DataFrame({"feature_1": [1.0, 2.0, 3.0, 4.0], "feature_2": [2.0, 3.0, 1.0, 5.0]})
        y_dummy = np.array([0, 1, 0, 1])
        prep = TabularPreprocessor(num_cols=["feature_1", "feature_2"], cat_cols=[])
        prep.fit(df_dummy)
        X_prep = prep.transform(df_dummy)
        sk_model = DecisionTreeClassifier(random_state=123)
        sk_model.fit(X_prep, y_dummy)

        joblib.dump(sk_model, art_path)
        joblib.dump(prep, prep_path)

        cand_ver = self.repo.create_model_version(
            model_id=model_id,
            version_number=version_number,
            algorithm="decision_tree",
            storage_path=art_path,
            is_champion=False,
            status=status,
            project_id=project_id,
            metrics={"macro_f1": 0.9000, "accuracy": 0.9000},
        )
        cand_id = str(cand_ver["id"])

        fingerprint = f"fp_evidence_{uuid.uuid4().hex}"
        exec_id = f"exec_{uuid.uuid4().hex}"

        # Resolve champion id if not explicitly passed
        if not incumbent_id:
            champ = self.repo.get_champion_model_version(project_id)
            if champ:
                incumbent_id = str(champ[1].get("id"))

        # Create adaptation execution record bound to fingerprint
        self.repo.create_adaptation_execution(
            project_id=project_id,
            decision_id=f"dec_{uuid.uuid4().hex}",
            action_type="RETRAIN",
            status="SUCCEEDED",
            evidence_fingerprint=fingerprint,
            execution_id=exec_id,
        )

        # Server-side policy approval in project metadata
        if approve_policy and policy_version:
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
                        approved_by=self.user_1_id,
                        status="approved",
                    )
                self.repo.update("projects", project_id, {"metadata": meta})

        # Baseline metrics with policy provenance
        baseline_metrics: Dict[str, Any] = {"macro_f1": 0.8500}
        if policy_version is not None:
            baseline_metrics["evaluation_policy_version"] = policy_version
            if policy_version == "multi_metric_v1":
                baseline_metrics["policy_content_hash"] = MultiMetricPolicyConfig().content_hash()

        # Create validation record
        self.repo.store_candidate_validation(
            execution_id=exec_id,
            candidate_model_version_id=cand_id,
            baseline_model_version_id=str(incumbent_id or uuid.uuid4()),
            candidate_score=0.9000,
            incumbent_score=0.8500,
            gain=gain,
            passed=passed_validation,
            margin_threshold=0.0100,
            rejection_reasons=[] if passed_validation else ["INSUFFICIENT_IMPROVEMENT"],
            candidate_metrics={"macro_f1": 0.9000},
            baseline_metrics=baseline_metrics,
        )

        return cand_id, fingerprint, exec_id

    # --------------------------------------------------------------------------
    # Test 1: Successful Candidate Promotion
    # --------------------------------------------------------------------------
    def test_01_promote_validated_candidate_success(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()
        cand_id, fingerprint, exec_id = self._create_candidate_model_version(project_id, model_id, version_number=2)

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fingerprint,
                "promotion_reason": "Verified +0.0500 Macro-F1 improvement on fresh holdout partition.",
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertEqual(data["status"], "SUCCESS")
        self.assertEqual(data["action_type"], "PROMOTION")
        self.assertEqual(data["new_champion_version_id"], cand_id)
        self.assertEqual(data["prior_champion_version_id"], mv1_id)

        # Verify database state
        cand_rec = self.repo.get_by_id("model_versions", cand_id)
        self.assertTrue(cand_rec["is_champion"])
        self.assertEqual(cand_rec["status"], "active")

        prior_rec = self.repo.get_by_id("model_versions", mv1_id)
        self.assertFalse(prior_rec["is_champion"])
        self.assertEqual(prior_rec["status"], "archived")

        # Verify exactly one champion exists in project
        _, active_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(active_champ["id"]), cand_id)

        # Verify promotion lineage record
        history = self.repo.list_champion_promotions(project_id)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["action_type"], "PROMOTION")
        self.assertEqual(history[0]["candidate_model_version_id"], cand_id)
        self.assertEqual(history[0]["prior_champion_version_id"], mv1_id)

    # --------------------------------------------------------------------------
    # Test 2: Unvalidated Candidate Cannot Be Promoted
    # --------------------------------------------------------------------------
    def test_02_promote_unvalidated_candidate_fails(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()
        # Candidate created without a validation record
        cand_ver = self.repo.create_model_version(
            model_id=model_id,
            version_number=2,
            algorithm="decision_tree",
            storage_path=f"artifacts/models/{project_id}/incumbent_classifier/v1/model.joblib",
            is_champion=False,
            status="candidate",
            project_id=project_id,
        )
        cand_id = str(cand_ver["id"])

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": "dummy_fp",
                "promotion_reason": "Attempting unvalidated promotion",
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("CANDIDATE_NOT_VALIDATED", res.json()["detail"])

        # Incumbent champion remains active
        _, active_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(active_champ["id"]), mv1_id)

    # --------------------------------------------------------------------------
    # Test 3: Rejected Candidate Cannot Be Promoted
    # --------------------------------------------------------------------------
    def test_03_promote_rejected_candidate_fails(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()
        cand_id, fingerprint, _ = self._create_candidate_model_version(
            project_id, model_id, version_number=2, passed_validation=False, status="rejected"
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fingerprint,
                "promotion_reason": "Attempting rejected candidate promotion",
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("REJECTED_CANDIDATE_CANNOT_BE_PROMOTED", res.json()["detail"])

        # Incumbent champion remains active
        _, active_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(active_champ["id"]), mv1_id)

    # --------------------------------------------------------------------------
    # Test 4: Stale Evidence Fingerprint Protection
    # --------------------------------------------------------------------------
    def test_04_promote_stale_evidence_fingerprint_fails(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()
        cand_id, valid_fingerprint, _ = self._create_candidate_model_version(project_id, model_id, version_number=2)

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": "tampered_or_stale_fingerprint_xyz",
                "promotion_reason": "Testing fingerprint mismatch",
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 409)
        self.assertIn("STALE_EVIDENCE_ERROR", res.json()["detail"])

        # Incumbent champion remains active
        _, active_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(active_champ["id"]), mv1_id)

    # --------------------------------------------------------------------------
    # Test 5: Stale Expected Champion Version Protection
    # --------------------------------------------------------------------------
    def test_05_promote_stale_champion_version_fails(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()
        cand_id, fingerprint, _ = self._create_candidate_model_version(project_id, model_id, version_number=2)

        wrong_champ_id = str(uuid.uuid4())
        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": wrong_champ_id,
                "expected_evidence_fingerprint": fingerprint,
                "promotion_reason": "Testing stale champion version",
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 409)
        self.assertIn("STALE_CHAMPION_ERROR", res.json()["detail"])

        # Incumbent champion remains active
        _, active_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(active_champ["id"]), mv1_id)

    # --------------------------------------------------------------------------
    # Test 6: Competing Concurrent Promotions Fails Safely (Optimistic CAS)
    # --------------------------------------------------------------------------
    def test_06_concurrent_promotion_attempts_atomic_locking(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()
        cand_a_id, fp_a, _ = self._create_candidate_model_version(project_id, model_id, version_number=2)
        cand_b_id, fp_b, _ = self._create_candidate_model_version(project_id, model_id, version_number=3)

        # Worker 1 promotes Candidate A against MV1
        res1 = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_a_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fp_a,
                "promotion_reason": "Worker 1 promotion",
            },
            headers=self.headers_1,
        )
        self.assertEqual(res1.status_code, 200)

        # Worker 2 concurrently attempts to promote Candidate B also expecting MV1 as champion
        res2 = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_b_id,
                "expected_current_champion_version_id": mv1_id,  # Stale! Current champion is now cand_a_id
                "expected_evidence_fingerprint": fp_b,
                "promotion_reason": "Worker 2 competing promotion",
            },
            headers=self.headers_1,
        )
        self.assertEqual(res2.status_code, 409)
        self.assertIn("STALE_CHAMPION_ERROR", res2.json()["detail"])

        # Verify exactly one champion exists in project (Candidate A)
        _, active_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(active_champ["id"]), cand_a_id)

    # --------------------------------------------------------------------------
    # Test 7: Corrupted Candidate Artifact Rejection (Pre-Flight Smoke Test)
    # --------------------------------------------------------------------------
    def test_07_corrupted_candidate_artifact_fails_preflight(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()
        cand_id, fingerprint, _ = self._create_candidate_model_version(project_id, model_id, version_number=2)

        # Corrupt candidate model.joblib
        cand_path = Path(f"artifacts/models/{project_id}/incumbent_classifier/v2/model.joblib")
        cand_path.write_bytes(b"CORRUPTED_BYTES_HERE")

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fingerprint,
                "promotion_reason": "Attempting promotion with corrupted model artifact",
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 422)
        self.assertIn("CANDIDATE_ARTIFACT_UNREADABLE", res.json()["detail"])

        # In persistence, candidate is NOT promoted and incumbent remains active
        cand_rec = self.repo.get_by_id("model_versions", cand_id)
        self.assertFalse(cand_rec["is_champion"])
        _, active_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(active_champ["id"]), mv1_id)

    # --------------------------------------------------------------------------
    # Test 8: Safe Rollback to Prior Champion
    # --------------------------------------------------------------------------
    def test_08_rollback_to_prior_champion_success(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()
        cand_id, fingerprint, _ = self._create_candidate_model_version(project_id, model_id, version_number=2)

        # 1. Promote Candidate v2 to champion
        self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fingerprint,
                "promotion_reason": "Initial promotion to v2",
            },
            headers=self.headers_1,
        )

        # 2. Roll back from v2 to v1
        res = self.client.post(
            "/api/v1/adaptation/models/rollback",
            json={
                "project_id": project_id,
                "target_model_version_id": mv1_id,
                "expected_current_champion_version_id": cand_id,
                "rollback_reason": "Observed drift anomaly in v2; rolling back to verified baseline v1.",
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertEqual(data["status"], "SUCCESS")
        self.assertEqual(data["action_type"], "ROLLBACK")
        self.assertEqual(data["new_champion_version_id"], mv1_id)
        self.assertEqual(data["prior_champion_version_id"], cand_id)

        # Verify database state after rollback
        v1_rec = self.repo.get_by_id("model_versions", mv1_id)
        self.assertTrue(v1_rec["is_champion"])
        self.assertEqual(v1_rec["status"], "active")

        v2_rec = self.repo.get_by_id("model_versions", cand_id)
        self.assertFalse(v2_rec["is_champion"])
        self.assertEqual(v2_rec["status"], "archived")

        # Verify exactly one champion exists in project
        _, active_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(active_champ["id"]), mv1_id)

        # Lineage record check
        history = self.repo.list_champion_promotions(project_id)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[1]["action_type"], "ROLLBACK")
        self.assertEqual(history[1]["candidate_model_version_id"], mv1_id)

    # --------------------------------------------------------------------------
    # Test 9: Self-Rollback to Current Champion Fails
    # --------------------------------------------------------------------------
    def test_09_rollback_to_current_champion_fails(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()

        res = self.client.post(
            "/api/v1/adaptation/models/rollback",
            json={
                "project_id": project_id,
                "target_model_version_id": mv1_id,
                "expected_current_champion_version_id": mv1_id,
                "rollback_reason": "Attempting self rollback",
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("CANNOT_ROLLBACK_TO_CURRENT_CHAMPION", res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 10: Rollback to Rejected Model Fails
    # --------------------------------------------------------------------------
    def test_10_rollback_to_rejected_model_fails(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()
        cand_id, _, _ = self._create_candidate_model_version(
            project_id, model_id, version_number=2, passed_validation=False, status="rejected"
        )

        res = self.client.post(
            "/api/v1/adaptation/models/rollback",
            json={
                "project_id": project_id,
                "target_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "rollback_reason": "Attempting rollback to rejected model",
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("CANNOT_ROLLBACK_TO_REJECTED_MODEL", res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 11: Rollback Rejection with Corrupted Target Artifact
    # --------------------------------------------------------------------------
    def test_11_rollback_with_corrupted_target_artifact_fails(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()
        cand_id, fingerprint, _ = self._create_candidate_model_version(project_id, model_id, version_number=2)

        # Promote to v2
        self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fingerprint,
                "promotion_reason": "Promotion to v2",
            },
            headers=self.headers_1,
        )

        # Corrupt v1 artifact
        v1_path = Path(f"artifacts/models/{project_id}/incumbent_classifier/v1/model.joblib")
        v1_path.write_bytes(b"CORRUPTED_V1_BYTES")

        res = self.client.post(
            "/api/v1/adaptation/models/rollback",
            json={
                "project_id": project_id,
                "target_model_version_id": mv1_id,
                "expected_current_champion_version_id": cand_id,
                "rollback_reason": "Rollback test with corrupted target",
            },
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 422)
        self.assertIn("TARGET_ARTIFACT_CORRUPTED", res.json()["detail"])

        # Current champion remains cand_id (v2)
        _, active_champ = self.repo.get_champion_model_version(project_id)
        self.assertEqual(str(active_champ["id"]), cand_id)

    # --------------------------------------------------------------------------
    # Test 12: Cross-Tenant Isolation and RBAC Authorization
    # --------------------------------------------------------------------------
    def test_12_cross_tenant_promotion_and_rbac_isolation(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()
        cand_id, fingerprint, _ = self._create_candidate_model_version(project_id, model_id, version_number=2)

        # Add User 3 as project member with viewer role only
        self.repo.insert(
            "project_members",
            {"project_id": project_id, "user_id": self.user_3_id, "role": "viewer"},
        )

        # Viewer role cannot promote (admin/editor required)
        res_viewer = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fingerprint,
                "promotion_reason": "Viewer promotion attempt",
            },
            headers=self.headers_viewer,
        )
        self.assertEqual(res_viewer.status_code, 403)

        # External tenant cannot promote
        res_tenant2 = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fingerprint,
                "promotion_reason": "Tenant 2 promotion attempt",
            },
            headers=self.headers_tenant_2,
        )
        self.assertEqual(res_tenant2.status_code, 403)

    # --------------------------------------------------------------------------
    # Test 13: Champion History Timeline Retrieval
    # --------------------------------------------------------------------------
    def test_13_get_champion_history_timeline(self):
        project_id, model_id, mv1_id = self._setup_test_project_and_champion()
        cand_id, fingerprint, _ = self._create_candidate_model_version(project_id, model_id, version_number=2)

        self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fingerprint,
                "promotion_reason": "Promotion for history test",
            },
            headers=self.headers_1,
        )

        res = self.client.get(
            f"/api/v1/adaptation/projects/{project_id}/champion/history",
            headers=self.headers_1,
        )
        self.assertEqual(res.status_code, 200)
        history = res.json()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["action_type"], "PROMOTION")
        self.assertEqual(history[0]["candidate_model_version_id"], cand_id)


if __name__ == "__main__":
    unittest.main()
