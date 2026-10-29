"""AMDA Stage 4.3.6: Targeted Champion Lifecycle Audit Remediation Test Suite.

Verifies:
1. DEF-AUDIT-04: Database rejection from PostgREST/PostgreSQL never triggers local store mutation.
2. DEF-AUDIT-04: Transport/connection errors raise ChampionSwapConnectionError without split-brain mutation.
3. DEF-AUDIT-04: Read timeouts raise ChampionSwapUncertainCommitError without local memory fallback.
4. DEF-AUDIT-04: Uncertain commit outcomes follow documented reconciliation path via reconcile_swap_commit_status.
5. DEF-AUDIT-04: Pre-flight client errors (missing IDs, self-swap) raise ChampionSwapClientError.
6. DEF-AUDIT-03: Candidate validation with exact canonical fingerprint promotes successfully when approved.
7. DEF-AUDIT-03: Missing policy_content_hash in validation record fails closed (POLICY_APPROVAL_PENDING).
8. DEF-AUDIT-03: Malformed policy_content_hash fails closed (POLICY_APPROVAL_PENDING).
9. DEF-AUDIT-03: Altered thresholds with same version string (non-canonical fingerprint) fails closed.
10. DEF-AUDIT-03: Revoked policy approval causes promotion to fail closed (POLICY_APPROVAL_PENDING).
11. DEF-AUDIT-03: Cross-project policy approval isolation (Project B approval does not authorize Project A).
12. DEF-AUDIT-03: Structured policy_approvals table and API endpoints (approve / revoke / list).
13. DEF-AUDIT-05: Strict UUID v4 compliance for all user identifiers across champion lifecycle entities.
14. Migration 20261026000005 syntax and schema declarations for policy_approvals.
"""

from __future__ import annotations
import os
import uuid
import unittest
from unittest.mock import MagicMock, patch
from pathlib import Path
from typing import Dict, Any, Tuple
import sqlparse
import httpx
from postgrest.exceptions import APIError
from fastapi.testclient import TestClient
from sklearn.ensemble import RandomForestClassifier

os.environ["AMDA_PERSISTENCE_MODE"] = "local_memory"

from amda.api.app import app
from amda.api.security import create_access_token, AuthUser
from amda.persistence.repository import (
    AMDARepository,
    repo as global_repo,
    ChampionSwapError,
    ChampionSwapClientError,
    ChampionSwapDatabaseError,
    ChampionSwapConnectionError,
    ChampionSwapUncertainCommitError,
)
from amda.persistence.client import LocalMemoryStore
from amda.models.registry import ModelRegistry
from amda.services.champion_lifecycle_service import (
    ChampionLifecycleService,
    PROVISIONAL_POLICY_VERSION,
)
from amda.services.candidate_evaluation_policy import (
    MultiMetricEvaluationPolicy,
    MultiMetricPolicyConfig,
)
from amda.agents.automl_tools import TabularPreprocessor


class TestStage436Remediation(unittest.TestCase):
    """Test suite covering Stage 4.3.6 targeted audit remediation."""

    @classmethod
    def setUpClass(cls):
        # Explicit local backend for test suite operations
        global_repo.mode = "local_memory"
        global_repo.client = None
        cls.client = TestClient(app)
        cls.repo = AMDARepository(mode="local_memory")
        cls.registry = ModelRegistry()
        cls.service = ChampionLifecycleService(repo=cls.repo, registry=cls.registry)

        # Valid UUID v4 user identities (DEF-AUDIT-05)
        cls.owner_user_id = str(uuid.uuid4())
        cls.owner_token = create_access_token(
            user_id=cls.owner_user_id,
            email="owner@example.com",
            display_name="Project Owner",
            role="admin",
        )
        cls.owner_headers = {"Authorization": f"Bearer {cls.owner_token}"}

        cls.viewer_user_id = str(uuid.uuid4())
        cls.viewer_token = create_access_token(
            user_id=cls.viewer_user_id,
            email="viewer@example.com",
            display_name="Project Viewer",
            role="user",
        )
        cls.viewer_headers = {"Authorization": f"Bearer {cls.viewer_token}"}

    def _setup_test_project(self) -> Tuple[str, str, str]:
        """Creates a project with an active champion model."""
        proj = self.repo.create_project(
            name=f"RemediationProj_{uuid.uuid4().hex[:6]}",
            owner_id=self.owner_user_id,
        )
        project_id = str(proj["id"])

        model_rec = self.repo.register_model(
            project_id=project_id,
            dataset_id=str(uuid.uuid4()),
            name="incumbent_classifier",
            task_type="binary_classification",
        )
        model_id = str(model_rec["id"])

        sk_model = RandomForestClassifier(n_estimators=10, random_state=42)
        prep = TabularPreprocessor(num_cols=["f1"], cat_cols=[])
        import pandas as pd
        import joblib
        df = pd.DataFrame({"f1": [1.0, 2.0, 3.0, 4.0, 5.0], "target": [0, 1, 0, 1, 0]})
        prep.fit(df[["f1"]])
        sk_model.fit(prep.transform(df[["f1"]]), df["target"].values)

        model_dir = Path(f"artifacts/models/{project_id}/incumbent_classifier/v1")
        model_dir.mkdir(parents=True, exist_ok=True)
        art_path = model_dir / "model.joblib"
        prep_path = model_dir / "preprocessor.joblib"
        joblib.dump(sk_model, art_path)
        joblib.dump(prep, prep_path)

        mv1_rec = self.repo.create_model_version(
            model_id=model_id,
            version_number=1,
            storage_path=str(art_path),
            algorithm="random_forest",
            hyperparameters={"n_estimators": 10},
            metrics={"macro_f1": 0.85},
            is_champion=True,
            status="active",
            project_id=project_id,
        )
        mv1_id = str(mv1_rec["id"])
        return project_id, model_id, mv1_id

    def _create_candidate(
        self,
        project_id: str,
        model_id: str,
        policy_version: str = "multi_metric_v1",
        content_hash: Any = "canonical",
        passed: bool = True,
    ) -> Tuple[str, str, str]:
        """Creates a candidate model version and associated validation record."""
        import pandas as pd
        import joblib
        sk_model = RandomForestClassifier(n_estimators=20, random_state=42)
        prep = TabularPreprocessor(num_cols=["f1"], cat_cols=[])
        df = pd.DataFrame({"f1": [1.0, 2.0, 3.0, 4.0, 5.0], "target": [0, 1, 0, 1, 0]})
        prep.fit(df[["f1"]])
        sk_model.fit(prep.transform(df[["f1"]]), df["target"].values)

        cand_dir = Path(f"artifacts/models/{project_id}/candidate_classifier/v2")
        cand_dir.mkdir(parents=True, exist_ok=True)
        art_path = cand_dir / "model.joblib"
        prep_path = cand_dir / "preprocessor.joblib"
        joblib.dump(sk_model, art_path)
        joblib.dump(prep, prep_path)

        cand_rec = self.repo.create_model_version(
            model_id=model_id,
            version_number=2,
            storage_path=str(art_path),
            algorithm="random_forest",
            hyperparameters={"n_estimators": 20},
            metrics={"macro_f1": 0.92},
            is_champion=False,
            status="candidate",
            project_id=project_id,
        )
        cand_id = str(cand_rec["id"])

        fp = f"fp_evidence_{uuid.uuid4().hex[:12]}"
        exec_id = str(uuid.uuid4())
        self.repo.create_adaptation_execution(
            project_id=project_id,
            decision_id=str(uuid.uuid4()),
            action_type="RETRAIN",
            evidence_fingerprint=fp,
            status="SUCCEEDED",
            execution_id=exec_id,
        )

        effective_hash = MultiMetricPolicyConfig().content_hash() if content_hash == "canonical" else content_hash
        cand_metrics: Dict[str, Any] = {"macro_f1": 0.92, "evaluation_policy_version": policy_version}
        base_metrics: Dict[str, Any] = {"macro_f1": 0.85, "evaluation_policy_version": policy_version}

        if effective_hash is not None:
            cand_metrics["policy_content_hash"] = effective_hash
            base_metrics["policy_content_hash"] = effective_hash

        _, curr_champ = self.repo.get_champion_model_version(project_id)
        champ_id = str(curr_champ["id"]) if curr_champ else str(uuid.uuid4())

        self.repo.store_candidate_validation(
            execution_id=exec_id,
            candidate_model_version_id=cand_id,
            baseline_model_version_id=champ_id,
            candidate_score=0.92,
            incumbent_score=0.85,
            gain=0.07,
            passed=passed,
            margin_threshold=0.0100,
            rejection_reasons=[] if passed else ["REJECTED_TEST"],
            candidate_metrics=cand_metrics,
            baseline_metrics=base_metrics,
        )

        return cand_id, fp, exec_id

    # ==========================================================================
    # DEF-AUDIT-04: Safe RPC Error Handling & Persistence Isolation Tests
    # ==========================================================================

    def test_01_database_rejection_never_triggers_local_store_mutation(self):
        """Proves that a PostgREST/PostgreSQL error aborts and NEVER falls back to local memory."""
        # Create a repo explicitly in supabase_cloud mode
        cloud_repo = AMDARepository(mode="supabase_cloud")
        mock_client = MagicMock()
        cloud_repo.client = mock_client

        # Simulate PostgREST raising APIError (e.g. STALE_CHAMPION_ERROR)
        mock_error = APIError({
            "code": "P0001",
            "message": "STALE_CHAMPION_ERROR: Incumbent is no longer active champion",
            "details": "CAS expected version does not match",
            "hint": "Check model_versions for current active champion",
        })
        mock_client.rpc.return_value.execute.side_effect = mock_error

        # Ensure local store is NOT mutated
        with patch.object(cloud_repo.local, "atomic_swap_champion") as mock_local_swap:
            with self.assertRaises(ChampionSwapDatabaseError) as cm:
                cloud_repo.atomic_swap_champion(
                    project_id=str(uuid.uuid4()),
                    expected_prior_champion_id=str(uuid.uuid4()),
                    target_candidate_id=str(uuid.uuid4()),
                    action_type="PROMOTION",
                    reason="Test promotion",
                )

            # Assert error message and code preserved
            self.assertIn("STALE_CHAMPION_ERROR", str(cm.exception))
            self.assertEqual(cm.exception.code, "P0001")
            # CRITICAL: Verify local store was NEVER invoked
            mock_local_swap.assert_not_called()

    def test_02_transport_connection_error_raises_without_split_brain(self):
        """Proves that transport connection errors raise ChampionSwapConnectionError without local mutation."""
        cloud_repo = AMDARepository(mode="supabase_cloud")
        mock_client = MagicMock()
        cloud_repo.client = mock_client

        # Simulate connection error before request processed
        mock_client.rpc.return_value.execute.side_effect = httpx.ConnectError("Connection refused by database proxy")

        with patch.object(cloud_repo.local, "atomic_swap_champion") as mock_local_swap:
            with self.assertRaises(ChampionSwapConnectionError) as cm:
                cloud_repo.atomic_swap_champion(
                    project_id=str(uuid.uuid4()),
                    expected_prior_champion_id=str(uuid.uuid4()),
                    target_candidate_id=str(uuid.uuid4()),
                    action_type="PROMOTION",
                    reason="Test promotion",
                )

            self.assertIn("Connection refused", str(cm.exception))
            mock_local_swap.assert_not_called()

    def test_03_read_timeout_raises_uncertain_commit_error(self):
        """Proves that a timeout awaiting server response raises ChampionSwapUncertainCommitError without mutation."""
        cloud_repo = AMDARepository(mode="supabase_cloud")
        mock_client = MagicMock()
        cloud_repo.client = mock_client

        cand_id = str(uuid.uuid4())
        proj_id = str(uuid.uuid4())
        idem_key = f"idem_key_{uuid.uuid4().hex[:8]}"

        # Simulate read timeout
        mock_client.rpc.return_value.execute.side_effect = httpx.ReadTimeout("Server timed out after 30s")

        with patch.object(cloud_repo.local, "atomic_swap_champion") as mock_local_swap:
            with self.assertRaises(ChampionSwapUncertainCommitError) as cm:
                cloud_repo.atomic_swap_champion(
                    project_id=proj_id,
                    expected_prior_champion_id=str(uuid.uuid4()),
                    target_candidate_id=cand_id,
                    action_type="PROMOTION",
                    reason="Test promotion",
                    idempotency_key=idem_key,
                )

            self.assertIn("Commit status is UNKNOWN", str(cm.exception))
            self.assertEqual(cm.exception.idempotency_key, idem_key)
            self.assertEqual(cm.exception.candidate_id, cand_id)
            mock_local_swap.assert_not_called()

    def test_04_uncertain_commit_reconciliation_path(self):
        """Proves that reconcile_swap_commit_status inspects authoritative state accurately."""
        repo = AMDARepository(mode="local_memory")
        proj_id = str(uuid.uuid4())
        cand_id = str(uuid.uuid4())
        prior_id = str(uuid.uuid4())
        idem_key = "recon_test_key_001"

        # 1. Before commit: reconciliation returns None (confirmed not committed)
        recon_before = repo.reconcile_swap_commit_status(
            project_id=proj_id,
            target_candidate_id=cand_id,
            idempotency_key=idem_key,
        )
        self.assertIsNone(recon_before)

        # 2. Simulate transaction committed: insert records
        repo.local.tables["model_versions"][prior_id] = {
            "id": prior_id,
            "project_id": proj_id,
            "is_champion": False,
            "status": "archived",
        }
        repo.local.tables["model_versions"][cand_id] = {
            "id": cand_id,
            "project_id": proj_id,
            "is_champion": True,
            "status": "active",
        }
        repo.store_champion_promotion(
            project_id=proj_id,
            candidate_model_version_id=cand_id,
            prior_champion_version_id=prior_id,
            action_type="PROMOTION",
            reason="Authoritative reconciliation test",
            status="APPLIED",
            metadata={"idempotency_key": idem_key},
        )
        # Add idempotency_key at top-level for local store lookup
        promos = repo.local.select("champion_promotions", {"project_id": proj_id})
        for p in promos:
            p["idempotency_key"] = idem_key

        # 3. After commit: reconciliation returns authoritative records
        recon_after = repo.reconcile_swap_commit_status(
            project_id=proj_id,
            target_candidate_id=cand_id,
            idempotency_key=idem_key,
        )
        self.assertIsNotNone(recon_after)
        prior_rec, target_rec, promo_rec = recon_after
        self.assertEqual(target_rec["id"], cand_id)
        self.assertTrue(target_rec["is_champion"])
        self.assertEqual(promo_rec["idempotency_key"], idem_key)

    def test_05_preflight_client_validation_errors(self):
        """Proves that invalid arguments reject with ChampionSwapClientError before sending request."""
        cloud_repo = AMDARepository(mode="supabase_cloud")
        cloud_repo.client = MagicMock()

        same_id = str(uuid.uuid4())
        # Self-swap rejection
        with self.assertRaises(ChampionSwapClientError) as cm:
            cloud_repo.atomic_swap_champion(
                project_id=str(uuid.uuid4()),
                expected_prior_champion_id=same_id,
                target_candidate_id=same_id,
            )
        self.assertIn("Self-swap rejected", str(cm.exception))

        # Missing project_id
        with self.assertRaises(ChampionSwapClientError):
            cloud_repo.atomic_swap_champion(
                project_id="",
                expected_prior_champion_id=str(uuid.uuid4()),
                target_candidate_id=str(uuid.uuid4()),
            )

    # ==========================================================================
    # DEF-AUDIT-03: Exact Policy Configuration Fingerprint Gate Tests
    # ==========================================================================

    def test_06_matching_canonical_fingerprint_promotes_successfully(self):
        """Proves that a candidate validated under approved canonical fingerprint promotes successfully."""
        project_id, model_id, mv1_id = self._setup_test_project()
        canon_hash = MultiMetricPolicyConfig().content_hash()

        # Approve policy with exact canonical hash
        self.service.approve_evaluation_policy_for_project(
            project_id=project_id,
            policy_version="multi_metric_v1",
            user=AuthUser(id=self.owner_user_id, email="owner@example.com", display_name="Owner", role="admin"),
            policy_content_hash=canon_hash,
        )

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
                "promotion_reason": "Promoting with exact canonical fingerprint",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertEqual(data["status"], "SUCCESS")
        self.assertEqual(data["new_champion_version_id"], cand_id)

    def test_07_missing_fingerprint_in_validation_record_fails_closed(self):
        """Proves that a validation record lacking policy_content_hash fails closed."""
        project_id, model_id, mv1_id = self._setup_test_project()
        self.service.approve_evaluation_policy_for_project(
            project_id=project_id,
            policy_version="multi_metric_v1",
            user=AuthUser(id=self.owner_user_id, email="owner@example.com", display_name="Owner", role="admin"),
        )

        # Candidate with missing content hash
        cand_id, fp, _ = self._create_candidate(
            project_id=project_id,
            model_id=model_id,
            policy_version="multi_metric_v1",
            content_hash=None,  # Missing!
            passed=True,
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Missing fingerprint test",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("lacks required policy configuration content fingerprint", res.json()["detail"])

    def test_08_malformed_fingerprint_fails_closed(self):
        """Proves that an invalid format fingerprint (non-hex or wrong length) fails closed."""
        project_id, model_id, mv1_id = self._setup_test_project()
        self.service.approve_evaluation_policy_for_project(
            project_id=project_id,
            policy_version="multi_metric_v1",
            user=AuthUser(id=self.owner_user_id, email="owner@example.com", display_name="Owner", role="admin"),
        )

        # Malformed hash: not 16 hex chars
        cand_id, fp, _ = self._create_candidate(
            project_id=project_id,
            model_id=model_id,
            policy_version="multi_metric_v1",
            content_hash="not_a_valid_hex_hash",
            passed=True,
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Malformed fingerprint test",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("Malformed policy configuration content fingerprint", res.json()["detail"])

    def test_09_altered_thresholds_with_same_version_string_fails_closed(self):
        """Proves that altering configuration parameters with the same version string is rejected."""
        project_id, model_id, mv1_id = self._setup_test_project()
        self.service.approve_evaluation_policy_for_project(
            project_id=project_id,
            policy_version="multi_metric_v1",
            user=AuthUser(id=self.owner_user_id, email="owner@example.com", display_name="Owner", role="admin"),
        )

        # Non-canonical hash (altered config: e.g. margin_threshold lowered to 0.001)
        altered_cfg = MultiMetricPolicyConfig(margin_threshold=0.001)
        altered_hash = altered_cfg.content_hash()
        self.assertNotEqual(altered_hash, MultiMetricPolicyConfig().content_hash())

        cand_id, fp, _ = self._create_candidate(
            project_id=project_id,
            model_id=model_id,
            policy_version="multi_metric_v1",
            content_hash=altered_hash,
            passed=True,
        )

        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Altered threshold test",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("does not match canonical registered configuration", res.json()["detail"])

    def test_10_revoked_policy_approval_fails_closed(self):
        """Proves that revoking an approved policy immediately blocks candidate promotion."""
        project_id, model_id, mv1_id = self._setup_test_project()
        canon_hash = MultiMetricPolicyConfig().content_hash()

        # Approve first
        self.service.approve_evaluation_policy_for_project(
            project_id=project_id,
            policy_version="multi_metric_v1",
            user=AuthUser(id=self.owner_user_id, email="owner@example.com", display_name="Owner", role="admin"),
            policy_content_hash=canon_hash,
        )

        cand_id, fp, _ = self._create_candidate(
            project_id=project_id,
            model_id=model_id,
            policy_version="multi_metric_v1",
            content_hash=canon_hash,
            passed=True,
        )

        # Now revoke the policy approval
        res_revoke = self.client.post(
            f"/api/v1/adaptation/projects/{project_id}/policies/revoke",
            json={
                "policy_version": "multi_metric_v1",
                "policy_content_hash": canon_hash,
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res_revoke.status_code, 200)

        # Attempt promotion: must fail closed
        res_promo = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": project_id,
                "candidate_model_version_id": cand_id,
                "expected_current_champion_version_id": mv1_id,
                "expected_evidence_fingerprint": fp,
                "promotion_reason": "Promotion after revocation",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res_promo.status_code, 400)
        self.assertIn("has been revoked", res_promo.json()["detail"])

    def test_11_cross_project_policy_approval_isolation(self):
        """Proves that policy approval in Project B does NOT authorize promotion in Project A."""
        proj_a, model_a, mv1_a = self._setup_test_project()
        proj_b, model_b, mv1_b = self._setup_test_project()
        canon_hash = MultiMetricPolicyConfig().content_hash()

        # Approve policy ONLY in Project B
        self.service.approve_evaluation_policy_for_project(
            project_id=proj_b,
            policy_version="multi_metric_v1",
            user=AuthUser(id=self.owner_user_id, email="owner@example.com", display_name="Owner", role="admin"),
            policy_content_hash=canon_hash,
        )

        # Create candidate in Project A
        cand_a, fp_a, _ = self._create_candidate(
            project_id=proj_a,
            model_id=model_a,
            policy_version="multi_metric_v1",
            content_hash=canon_hash,
            passed=True,
        )

        # Promotion in Project A must be rejected
        res = self.client.post(
            "/api/v1/adaptation/models/promote",
            json={
                "project_id": proj_a,
                "candidate_model_version_id": cand_a,
                "expected_current_champion_version_id": mv1_a,
                "expected_evidence_fingerprint": fp_a,
                "promotion_reason": "Cross-project approval test",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("has not been approved for project", res.json()["detail"])

    def test_12_structured_policy_approval_endpoints_and_rbac(self):
        """Tests approve/revoke/list policy approval endpoints and RBAC constraints."""
        project_id, _, _ = self._setup_test_project()
        canon_hash = MultiMetricPolicyConfig().content_hash()

        # 1. Non-admin (viewer) cannot approve policy
        res_view = self.client.post(
            f"/api/v1/adaptation/projects/{project_id}/policies/approve",
            json={"policy_version": "multi_metric_v1", "policy_content_hash": canon_hash},
            headers=self.viewer_headers,
        )
        self.assertEqual(res_view.status_code, 403)

        # 2. Owner approves policy with canonical hash
        res_owner = self.client.post(
            f"/api/v1/adaptation/projects/{project_id}/policies/approve",
            json={"policy_version": "multi_metric_v1", "policy_content_hash": canon_hash},
            headers=self.owner_headers,
        )
        self.assertEqual(res_owner.status_code, 200)
        self.assertEqual(res_owner.json()["approved_policy_content_hash"], canon_hash)

        # 3. List approved policies
        res_list = self.client.get(
            f"/api/v1/adaptation/projects/{project_id}/policies/approved",
            headers=self.owner_headers,
        )
        self.assertEqual(res_list.status_code, 200)
        self.assertIn("multi_metric_v1", res_list.json())

    # ==========================================================================
    # DEF-AUDIT-05: UUID-Compatibility Verification Tests
    # ==========================================================================

    def test_13_uuid_compliance_on_lifecycle_entities(self):
        """Proves that all user IDs passed to promotion audit records are valid RFC 4122 UUID v4 strings."""
        project_id, model_id, mv1_id = self._setup_test_project()
        canon_hash = MultiMetricPolicyConfig().content_hash()

        self.service.approve_evaluation_policy_for_project(
            project_id=project_id,
            policy_version="multi_metric_v1",
            user=AuthUser(id=self.owner_user_id, email="owner@example.com", display_name="Owner", role="admin"),
            policy_content_hash=canon_hash,
        )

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
                "promotion_reason": "UUID compliance test promotion",
            },
            headers=self.owner_headers,
        )
        self.assertEqual(res.status_code, 200)

        # Inspect promotion audit record
        history = self.repo.list_champion_promotions(project_id)
        self.assertGreater(len(history), 0)
        latest_promo = history[-1]

        promoted_by = latest_promo.get("promoted_by")
        self.assertIsNotNone(promoted_by)
        # Must parse as valid RFC 4122 UUID without ValueError
        parsed_uuid = uuid.UUID(str(promoted_by))
        self.assertEqual(parsed_uuid.version, 4)
        self.assertEqual(str(parsed_uuid), self.owner_user_id)

    # ==========================================================================
    # Migration 20261026000005 Syntax and Declarations Test
    # ==========================================================================

    def test_14_migration_20261026000005_syntax(self):
        """Verifies that migration 20261026000005 exists, parses cleanly, and contains required schema."""
        mig_path = Path("supabase/migrations/20261026000005_policy_approval_fingerprint.sql")
        self.assertTrue(mig_path.exists(), "Migration 20261026000005 does not exist")
        content = mig_path.read_text(encoding="utf-8")

        parsed = sqlparse.parse(content)
        self.assertGreater(len(parsed), 0)

        self.assertIn("CREATE TABLE IF NOT EXISTS public.policy_approvals", content)
        self.assertIn("policy_content_hash", content)
        self.assertIn("uq_project_policy_approval", content)
        self.assertIn("candidate_validations", content)
        self.assertIn("ENABLE ROW LEVEL SECURITY", content)


if __name__ == "__main__":
    unittest.main()
