"""Stage 4.3.9 Single-Source Policy Approval Hardening Tests.

Verifies:
1. Legacy projects.metadata cannot independently authorize promotion (fails closed).
2. Authoritative public.policy_approvals table is the sole source of truth.
3. Matching canonical fingerprint, active status, project ID, and policy version are strictly required.
4. Revocation immediately invalidates promotion even if metadata claims approval.
5. Missing or malformed fingerprints fail closed.
6. RBAC on policy approval and revocation endpoints (admin/owner only).
7. Stale incumbent version or evidence fingerprint fails closed.
8. get_approved_evaluation_policies queries only authoritative policy_approvals table.
"""

import os
import uuid
import unittest
from pathlib import Path
from typing import Dict, Any, Tuple
import pandas as pd
import joblib
from fastapi.testclient import TestClient
from sklearn.tree import DecisionTreeClassifier

os.environ["AMDA_PERSISTENCE_MODE"] = "local_memory"

from amda.api.app import app
from amda.api.security import create_access_token, AuthUser
from amda.persistence.repository import AMDARepository, repo as global_repo
from amda.models.registry import ModelRegistry
from amda.services.champion_lifecycle_service import (
    ChampionLifecycleService,
    champion_lifecycle_service,
)
from amda.services.candidate_evaluation_policy import MultiMetricPolicyConfig
from amda.agents.automl_tools import TabularPreprocessor


class TestStage439SingleSourceApproval(unittest.TestCase):
    """Test suite for single-source policy approval hardening (Stage 4.3.9)."""

    @classmethod
    def setUpClass(cls):
        global_repo.mode = "local_memory"
        global_repo.client = None
        cls.client = TestClient(app)
        cls.repo = AMDARepository(mode="local_memory")
        cls.registry = ModelRegistry()
        cls.service = ChampionLifecycleService(repo=cls.repo, registry=cls.registry)

        cls.owner_id = str(uuid.uuid4())
        cls.owner_token = create_access_token(
            user_id=cls.owner_id,
            email="owner@example.com",
            display_name="Project Owner",
            role="admin",
        )
        cls.owner_headers = {"Authorization": f"Bearer {cls.owner_token}"}

        cls.viewer_id = str(uuid.uuid4())
        cls.viewer_token = create_access_token(
            user_id=cls.viewer_id,
            email="viewer@example.com",
            display_name="Project Viewer",
            role="user",
        )
        cls.viewer_headers = {"Authorization": f"Bearer {cls.viewer_token}"}

    def _setup_test_project(self) -> Tuple[str, str, str]:
        """Creates a project with an active champion model."""
        proj = self.repo.create_project(
            name=f"SingleSourceProj_{uuid.uuid4().hex[:6]}",
            owner_id=self.owner_id,
        )
        project_id = str(proj["id"])

        model_rec = self.repo.register_model(
            project_id=project_id,
            dataset_id=str(uuid.uuid4()),
            name="incumbent_classifier",
            task_type="binary_classification",
        )
        model_id = str(model_rec["id"])

        sk_model = DecisionTreeClassifier(random_state=42)
        prep = TabularPreprocessor(num_cols=["f1"], cat_cols=[])
        df = pd.DataFrame({"f1": [1.0, 2.0, 3.0, 4.0, 5.0], "target": [0, 1, 0, 1, 0]})
        prep.fit(df[["f1"]])
        sk_model.fit(prep.transform(df[["f1"]]), df["target"].values)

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
            algorithm="random_forest",
            hyperparameters={"seed": 42},
            metrics={"macro_f1": 0.85},
            is_champion=True,
            status="active",
            project_id=project_id,
        )
        return project_id, model_id, str(mv["id"])

    def _create_candidate(
        self,
        project_id: str,
        model_id: str,
        policy_version: str = "multi_metric_v1",
        content_hash: str = "canonical",
        passed: bool = True,
        incumbent_id: str = None,
    ) -> Tuple[str, str, str]:
        """Creates a candidate model version with validation provenance."""
        sk_model = DecisionTreeClassifier(random_state=42)
        prep = TabularPreprocessor(num_cols=["f1"], cat_cols=[])
        df = pd.DataFrame({"f1": [1.0, 2.0, 3.0, 4.0, 5.0], "target": [0, 1, 0, 1, 0]})
        prep.fit(df[["f1"]])
        sk_model.fit(prep.transform(df[["f1"]]), df["target"].values)

        cand_dir = Path(f"artifacts/models/{project_id}/incumbent_classifier/v2")
        cand_dir.mkdir(parents=True, exist_ok=True)
        art_path = cand_dir / "model.joblib"
        prep_path = cand_dir / "preprocessor.joblib"
        joblib.dump(sk_model, art_path)
        joblib.dump(prep, prep_path)

        mv = self.repo.create_model_version(
            model_id=model_id,
            version_number=2,
            storage_path=str(art_path),
            algorithm="random_forest",
            hyperparameters={"seed": 42},
            metrics={"macro_f1": 0.92},
            is_champion=False,
            status="candidate",
            project_id=project_id,
        )
        cand_id = str(mv["id"])

        fp = f"fp_exec_{uuid.uuid4().hex}"
        exec_id = f"exec_{uuid.uuid4().hex}"
        self.repo.create_adaptation_execution(
            project_id=project_id,
            decision_id=str(uuid.uuid4()),
            action_type="RETRAIN",
            evidence_fingerprint=fp,
            status="SUCCEEDED",
            execution_id=exec_id,
        )

        effective_hash = MultiMetricPolicyConfig().content_hash() if content_hash == "canonical" else content_hash
        cand_metrics = {"macro_f1": 0.92, "evaluation_policy_version": policy_version}
        base_metrics = {"macro_f1": 0.85, "evaluation_policy_version": policy_version}
        if effective_hash is not None:
            cand_metrics["policy_content_hash"] = effective_hash
            base_metrics["policy_content_hash"] = effective_hash

        _, active_champ = self.repo.get_champion_model_version(project_id)
        effective_incumbent = incumbent_id or (str(active_champ["id"]) if active_champ else str(uuid.uuid4()))

        self.repo.store_candidate_validation(
            execution_id=exec_id,
            candidate_model_version_id=cand_id,
            baseline_model_version_id=effective_incumbent,
            candidate_score=0.92,
            incumbent_score=0.85,
            gain=0.07,
            passed=passed,
            margin_threshold=0.0100,
            rejection_reasons=[] if passed else ["TEST_FAILURE"],
            candidate_metrics=cand_metrics,
            baseline_metrics=base_metrics,
        )
        return cand_id, fp, exec_id

    # --------------------------------------------------------------------------
    # Test 1: Legacy projects.metadata-only approval is strictly rejected
    # --------------------------------------------------------------------------
    def test_01_metadata_only_approval_is_rejected(self):
        """Proves that populating projects.metadata without policy_approvals row fails closed."""
        project_id, model_id, mv1_id = self._setup_test_project()
        canon_hash = MultiMetricPolicyConfig().content_hash()

        # Deliberately inject legacy approval into projects.metadata ONLY
        p_rec = self.repo.get_by_id("projects", project_id)
        meta = dict(p_rec.get("metadata") or {})
        meta["approved_evaluation_policy_versions"] = ["multi_metric_v1"]
        meta["approved_policy_fingerprints"] = {"multi_metric_v1": [canon_hash]}
        self.repo.update("projects", project_id, {"metadata": meta})

        # Ensure NO record exists in policy_approvals table
        records = self.repo.list_policy_approvals(project_id)
        self.assertEqual(len(records), 0)

        cand_id, fp, _ = self._create_candidate(
            project_id=project_id,
            model_id=model_id,
            policy_version="multi_metric_v1",
            content_hash=canon_hash,
            passed=True,
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Attempting promotion with metadata-only approval",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        detail = res.json()["detail"]
        self.assertIn("has not been approved for project", detail)
        self.assertIn("authoritative policy_approvals", detail)
        self.assertIn("Legacy project metadata cannot authorize promotion", detail)

    # --------------------------------------------------------------------------
    # Test 2: Active structured approval in policy_approvals promotes successfully
    # --------------------------------------------------------------------------
    def test_02_active_structured_approval_accepted(self):
        """Proves that a valid record in public.policy_approvals authorizes promotion."""
        project_id, model_id, mv1_id = self._setup_test_project()
        canon_hash = MultiMetricPolicyConfig().content_hash()

        # Approve policy via authoritative API endpoint
        res_app = self.client.post(
            f"/api/v1/adaptation/projects/{project_id}/policies/approve",
            json={
                "policy_version": "multi_metric_v1",
                "policy_content_hash": canon_hash,
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res_app.status_code, 200)

        # Confirm structured record is stored in policy_approvals
        approval = self.repo.get_policy_approval(project_id, "multi_metric_v1", canon_hash)
        self.assertIsNotNone(approval)
        self.assertEqual(approval["status"], "approved")

        cand_id, fp, _ = self._create_candidate(
            project_id=project_id,
            model_id=model_id,
            policy_version="multi_metric_v1",
            content_hash=canon_hash,
            passed=True,
        )

        res_promo = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Promoting with authoritative policy approval",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res_promo.status_code, 200)
        data = res_promo.json()
        self.assertEqual(data["status"], "SUCCESS")
        self.assertEqual(data["new_champion_version_id"], cand_id)

    # --------------------------------------------------------------------------
    # Test 3: Wrong project approval is rejected (cross-project isolation)
    # --------------------------------------------------------------------------
    def test_03_wrong_project_approval_rejected(self):
        """Proves policy approved in Project B cannot authorize promotion in Project A."""
        proj_a, model_a, mv1_a = self._setup_test_project()
        proj_b, model_b, mv1_b = self._setup_test_project()
        canon_hash = MultiMetricPolicyConfig().content_hash()

        # Approve policy ONLY in Project B
        self.repo.store_policy_approval(
            project_id=proj_b,
            policy_version="multi_metric_v1",
            policy_content_hash=canon_hash,
            approved_by=self.owner_id,
            status="approved",
        )

        # Candidate in Project A
        cand_a, fp_a, _ = self._create_candidate(
            project_id=proj_a,
            model_id=model_a,
            policy_version="multi_metric_v1",
            content_hash=canon_hash,
            passed=True,
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": proj_a,
                "candidate_model_version_id": cand_a,
                "expected_current_champion_version_id": mv1_a,
                "expected_evidence_fingerprint": fp_a,
                "promotion_reason": "Cross-project promotion attempt",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("has not been approved for project", res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 4: Revoked approval is rejected even if metadata claims approved
    # --------------------------------------------------------------------------
    def test_04_revoked_approval_rejected_even_if_metadata_claims_approval(self):
        """Proves that a revoked approval strictly blocks promotion even if metadata says approved."""
        project_id, model_id, mv1_id = self._setup_test_project()
        canon_hash = MultiMetricPolicyConfig().content_hash()

        # 1. Store approval
        self.repo.store_policy_approval(
            project_id=project_id,
            policy_version="multi_metric_v1",
            policy_content_hash=canon_hash,
            approved_by=self.owner_id,
            status="approved",
        )

        # 2. Revoke approval in policy_approvals
        self.repo.revoke_policy_approval(
            project_id=project_id,
            policy_version="multi_metric_v1",
            policy_content_hash=canon_hash,
            revoked_by=self.owner_id,
        )

        # 3. Deliberately tamper with metadata to claim approved
        p_rec = self.repo.get_by_id("projects", project_id)
        meta = dict(p_rec.get("metadata") or {})
        meta["approved_evaluation_policy_versions"] = ["multi_metric_v1"]
        meta["approved_policy_fingerprints"] = {"multi_metric_v1": [canon_hash]}
        self.repo.update("projects", project_id, {"metadata": meta})

        cand_id, fp, _ = self._create_candidate(
            project_id=project_id,
            model_id=model_id,
            policy_version="multi_metric_v1",
            content_hash=canon_hash,
            passed=True,
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Attempting promotion with revoked approval and forged metadata",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("has been revoked", res.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 5: Missing or malformed policy content hash fails closed
    # --------------------------------------------------------------------------
    def test_05_missing_or_malformed_hash_fails_closed(self):
        """Proves missing or malformed hashes are rejected before promotion."""
        project_id, model_id, mv1_id = self._setup_test_project()

        # Approve policy
        canon_hash = MultiMetricPolicyConfig().content_hash()
        self.repo.store_policy_approval(
            project_id=project_id,
            policy_version="multi_metric_v1",
            policy_content_hash=canon_hash,
            approved_by=self.owner_id,
            status="approved",
        )

        # 5a. Missing hash
        cand_id_missing, fp1, _ = self._create_candidate(
            project_id=project_id,
            model_id=model_id,
            policy_version="multi_metric_v1",
            content_hash=None,
            passed=True,
        )
        res1 = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id_missing,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fp1,
                "promotion_reason": "Missing hash test",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res1.status_code, 400)
        self.assertIn("lacks required policy configuration content fingerprint", res1.json()["detail"])

        # 5b. Malformed hash (8 chars)
        cand_id_malformed, fp2, _ = self._create_candidate(
            project_id=project_id,
            model_id=model_id,
            policy_version="multi_metric_v1",
            content_hash="bad_hash",
            passed=True,
        )
        res2 = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id_malformed,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fp2,
                "promotion_reason": "Malformed hash test",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res2.status_code, 400)
        self.assertIn("Malformed policy configuration content fingerprint", res2.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 6: Unauthorized users cannot approve or revoke policies
    # --------------------------------------------------------------------------
    def test_06_unauthorized_approval_and_revocation_rejected(self):
        """Proves non-admin/viewer users are rejected with HTTP 403."""
        project_id, _, _ = self._setup_test_project()
        canon_hash = MultiMetricPolicyConfig().content_hash()

        # Viewer attempts approval
        res_app = self.client.post(
            f"/api/v1/adaptation/projects/{project_id}/policies/approve",
            json={
                "policy_version": "multi_metric_v1",
                "policy_content_hash": canon_hash,
            },
            headers=self.viewer_headers,
        )
        self.assertEqual(res_app.status_code, 403)

        # Viewer attempts revocation
        res_rev = self.client.post(
            f"/api/v1/adaptation/projects/{project_id}/policies/revoke",
            json={
                "policy_version": "multi_metric_v1",
                "policy_content_hash": canon_hash,
            },
            headers=self.viewer_headers,
        )
        self.assertEqual(res_rev.status_code, 403)

    # --------------------------------------------------------------------------
    # Test 7: Stale incumbent version or evidence fingerprint is rejected
    # --------------------------------------------------------------------------
    def test_07_stale_incumbent_or_evidence_fingerprint_rejected(self):
        """Proves CAS staleness checks reject mismatched incumbent or evidence."""
        project_id, model_id, mv1_id = self._setup_test_project()
        canon_hash = MultiMetricPolicyConfig().content_hash()

        self.repo.store_policy_approval(
            project_id=project_id,
            policy_version="multi_metric_v1",
            policy_content_hash=canon_hash,
            approved_by=self.owner_id,
            status="approved",
        )

        cand_id, fp, _ = self._create_candidate(
            project_id=project_id,
            model_id=model_id,
            policy_version="multi_metric_v1",
            content_hash=canon_hash,
            passed=True,
        )

        # 7a. Stale incumbent
        fake_incumbent_id = str(uuid.uuid4())
        res_inc = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": fake_incumbent_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Stale incumbent test",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res_inc.status_code, 409)
        self.assertIn("STALE_CHAMPION_ERROR", res_inc.json()["detail"])

        # 7b. Stale evidence fingerprint
        res_fp = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": "stale_fake_fingerprint",
                "promotion_reason": "Stale evidence test",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res_fp.status_code, 409)
        self.assertIn("STALE_EVIDENCE_ERROR", res_fp.json()["detail"])

    # --------------------------------------------------------------------------
    # Test 8: get_approved_evaluation_policies queries only policy_approvals table
    # --------------------------------------------------------------------------
    def test_08_get_approved_policies_reflects_only_authoritative_table(self):
        """Proves approved policy listing ignores metadata and reflects policy_approvals table."""
        project_id, _, _ = self._setup_test_project()
        canon_hash = MultiMetricPolicyConfig().content_hash()

        # Inject legacy metadata
        p_rec = self.repo.get_by_id("projects", project_id)
        meta = dict(p_rec.get("metadata") or {})
        meta["approved_evaluation_policy_versions"] = ["legacy_meta_policy_v99"]
        self.repo.update("projects", project_id, {"metadata": meta})

        # Endpoint must NOT return legacy_meta_policy_v99
        res1 = self.client.get(
            f"/api/v1/adaptation/projects/{project_id}/policies/approved",
            headers=self.owner_headers,
        )
        self.assertEqual(res1.status_code, 200)
        self.assertNotIn("legacy_meta_policy_v99", res1.json())

        # Authoritatively approve multi_metric_v1
        self.repo.store_policy_approval(
            project_id=project_id,
            policy_version="multi_metric_v1",
            policy_content_hash=canon_hash,
            approved_by=self.owner_id,
            status="approved",
        )

        res2 = self.client.get(
            f"/api/v1/adaptation/projects/{project_id}/policies/approved",
            headers=self.owner_headers,
        )
        self.assertEqual(res2.status_code, 200)
        self.assertIn("multi_metric_v1", res2.json())


if __name__ == "__main__":
    unittest.main()
