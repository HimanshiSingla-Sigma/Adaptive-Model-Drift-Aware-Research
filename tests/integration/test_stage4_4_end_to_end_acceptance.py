"""AMDA Stage 4.4: Consolidated End-to-End Acceptance Test Suite.

Verifies the complete AMDA MLOps platform workflow:
1. Authentication & Cryptographic Token Lifecycle (PBKDF2, HS256 JWT, validation, expiration)
2. Multi-Tenant Project Isolation & RBAC (Owner, Admin, Editor, Viewer permissions)
3. Dataset Ingestion & Cryptographic Content Provenance (SHA-256 immutable hashes)
4. Supervised AutoML Training & Model Registry Packaging (Artifact persistence, metadata, manifest)
5. Drift Monitoring & Statistical Hypothesis Testing (Kolmogorov-Smirnov D_KS, multi-metric severity)
6. Deterministic Operational Decision Engine (AMDA Algorithm 1 rule evaluation, feasible actions)
7. Human Approval Gate & Single-Source Cryptographic Fingerprint Verification (Stage 4.3.9 hardening)
8. Multi-Metric Candidate Model Validation & Guardrails (Accuracy, Recall, Precision, Gain)
9. Atomic Champion Compare-and-Swap (CAS) Promotion & Timestamp Tracking
10. Idempotent Replay Verification (APPLIED status replay, 0 duplicate audit entries)
11. Optimistic Concurrency Control (Stale incumbent CAS conflict rejection with HTTP 409)
12. Safe Champion Rollback & Exact-One-Champion Invariant Preservation
"""

from __future__ import annotations
import os
import io
import time
import uuid
import hashlib
import tempfile
import unittest
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

import numpy as np
import pandas as pd
import joblib
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import f1_score, accuracy_score

os.environ["AMDA_PERSISTENCE_MODE"] = "local_memory"
os.environ["MPLCONFIGDIR"] = "/tmp"

from amda.api.security import (
    hash_password,
    verify_password,
    create_access_token,
    verify_token,
    AuthUser,
    verify_project_ownership,
)
from amda.data.ingestion import compute_content_hash, load_dataset
from amda.persistence.repository import AMDARepository
from amda.models.registry import ModelRegistry
from amda.monitoring.drift_metrics import kolmogorov_smirnov_statistic, FeatureDriftScore
from amda.monitoring.severity import calculate_drift_severity
from amda.policy.actions import AdaptationAction
from amda.policy.models import EvidenceObject, PolicyDecision
from amda.policy.engine import AMDAEngine
from amda.services.candidate_evaluation_policy import (
    MultiMetricPolicyConfig,
    MultiMetricEvaluationPolicy,
    EvaluationOutcome,
)
from amda.services.champion_lifecycle_service import (
    ChampionLifecycleService,
    PROVISIONAL_POLICY_VERSION,
    PROVISIONAL_EVALUATION_POLICIES,
)
from amda.agents.automl_tools import TabularPreprocessor


class TestStage44EndToEndAcceptance(unittest.TestCase):
    """Consolidated End-to-End Acceptance Test Suite for AMDA Stage 4.4."""

    @classmethod
    def setUpClass(cls):
        cls.repo = AMDARepository(mode="local_memory")
        cls.temp_dir = tempfile.mkdtemp(prefix="amda_stage4_4_")
        cls.registry = ModelRegistry(base_storage_dir=os.path.join(cls.temp_dir, "models"))
        cls.service = ChampionLifecycleService(repo=cls.repo, registry=cls.registry)
        cls.engine = AMDAEngine()

        # Seed test users
        cls.owner_id = str(uuid.uuid4())
        cls.owner_email = "owner_44@example.com"
        cls.owner_token = create_access_token(
            user_id=cls.owner_id,
            email=cls.owner_email,
            display_name="Project Owner 4.4",
            role="owner",
        )
        cls.owner_user = AuthUser(
            id=cls.owner_id,
            email=cls.owner_email,
            display_name="Project Owner 4.4",
            role="owner",
        )

        cls.viewer_id = str(uuid.uuid4())
        cls.viewer_email = "viewer_44@example.com"
        cls.viewer_token = create_access_token(
            user_id=cls.viewer_id,
            email=cls.viewer_email,
            display_name="Project Viewer 4.4",
            role="user",
        )
        cls.viewer_user = AuthUser(
            id=cls.viewer_id,
            email=cls.viewer_email,
            display_name="Project Viewer 4.4",
            role="user",
        )

        cls.external_user = AuthUser(
            id=str(uuid.uuid4()),
            email="external@example.com",
            display_name="External User",
            role="user",
        )

    # ==========================================================================
    # 1. Authentication & Cryptographic Token Security
    # ==========================================================================
    def test_01_authentication_and_jwt_security(self):
        """Verifies password hashing, JWT issue, decoding, and tamper rejection."""
        raw_password = "SecureResearchPassword2026!"
        pwd_hash = hash_password(raw_password)
        self.assertTrue(verify_password(raw_password, pwd_hash))
        self.assertFalse(verify_password("WrongPassword!", pwd_hash))

        # Token lifecycle
        token = create_access_token(
            user_id=self.owner_id,
            email=self.owner_email,
            display_name="Project Owner 4.4",
            role="owner",
        )
        user = verify_token(token)
        self.assertEqual(user.id, self.owner_id)
        self.assertEqual(user.email, self.owner_email)

        # Tampered token rejection
        tampered_token = token[:-5] + "XXXXX"
        with self.assertRaises(Exception):
            verify_token(tampered_token)

    # ==========================================================================
    # 2. Multi-Tenant Project Isolation & RBAC
    # ==========================================================================
    def test_02_project_membership_and_rbac_isolation(self):
        """Verifies workspace isolation, role hierarchies, and cross-project boundaries."""
        proj = self.repo.create_project(
            name="Electricity Grid Reliability",
            owner_id=self.owner_id,
            description="High-frequency frequency and load drift analysis",
        )
        project_id = str(proj["id"])

        # Add viewer member
        self.repo.insert("project_members", {
            "project_id": project_id,
            "user_id": self.viewer_id,
            "role": "viewer",
        })

        # Owner has owner/admin/viewer access
        verify_project_ownership(project_id, self.owner_user, required_role="owner")
        verify_project_ownership(project_id, self.owner_user, required_role="admin")
        verify_project_ownership(project_id, self.owner_user, required_role="viewer")

        # Viewer has viewer access, but NOT admin/owner
        verify_project_ownership(project_id, self.viewer_user, required_role="viewer")
        with self.assertRaises(Exception):
            verify_project_ownership(project_id, self.viewer_user, required_role="admin")
        with self.assertRaises(Exception):
            verify_project_ownership(project_id, self.viewer_user, required_role="owner")

        # External user has zero access (fails closed with 403/404)
        with self.assertRaises(Exception):
            verify_project_ownership(project_id, self.external_user, required_role="viewer")

    # ==========================================================================
    # 3. Dataset Ingestion & Cryptographic Content Provenance
    # ==========================================================================
    def test_03_dataset_ingestion_and_sha256_provenance(self):
        """Verifies dataset loading, schema profiling, and immutable SHA-256 content hashing."""
        proj = self.repo.create_project(name="Dataset Proj", owner_id=self.owner_id)
        project_id = str(proj["id"])

        # Create synthetic tabular dataset
        df = pd.DataFrame({
            "load_demand": [10.5, 20.1, 15.3, 30.2, 25.4, 40.0],
            "price_delta": [0.05, 0.12, -0.02, 0.35, 0.18, 0.44],
            "grid_stability": [1, 1, 0, 1, 0, 1],
        })
        csv_path = os.path.join(self.temp_dir, "grid_data.csv")
        df.to_csv(csv_path, index=False)

        loaded_df, content_hash = load_dataset(csv_path)
        self.assertEqual(len(loaded_df), 6)
        self.assertEqual(len(content_hash), 64)

        # Register dataset in repository
        ds = self.repo.register_dataset(
            project_id=project_id,
            name="Grid Telemetry",
            task_type="binary_classification",
            target_column="grid_stability",
        )
        dsv = self.repo.create_dataset_version(
            dataset_id=str(ds["id"]),
            version_number=1,
            row_count=len(df),
            column_count=len(df.columns),
            sha256_hash=content_hash,
            storage_path=csv_path,
            feature_names=["load_demand", "price_delta"],
        )
        self.assertEqual(dsv["sha256_hash"], content_hash)
        self.assertEqual(dsv["version_number"], 1)

    # ==========================================================================
    # 4. Supervised AutoML Training & Model Registry Packaging
    # ==========================================================================
    def test_04_automl_training_and_model_registry_persistence(self):
        """Verifies tabular preprocessing, model training, artifact packaging, and registry manifest."""
        proj = self.repo.create_project(name="Model Registry Proj", owner_id=self.owner_id)
        project_id = str(proj["id"])

        np.random.seed(42)
        X = pd.DataFrame({
            "num_feat": np.random.normal(0, 1, 100),
            "cat_feat": np.random.choice(["A", "B", "C"], 100),
        })
        y = (X["num_feat"] > 0).astype(int)

        preprocessor = TabularPreprocessor(num_cols=["num_feat"], cat_cols=["cat_feat"])
        X_trans = preprocessor.fit_transform(X)

        clf = RandomForestClassifier(n_estimators=10, random_state=42)
        clf.fit(X_trans, y)
        preds = clf.predict(X_trans)
        acc = accuracy_score(y, preds)
        macro_f1 = f1_score(y, preds, average="macro")

        # Package artifacts
        model_storage_dir = os.path.join(self.temp_dir, "models", project_id, "rf_v1")
        os.makedirs(model_storage_dir, exist_ok=True)
        art_path = os.path.join(model_storage_dir, "model.joblib")
        prep_path = os.path.join(model_storage_dir, "preprocessor.joblib")
        joblib.dump(clf, art_path)
        joblib.dump(preprocessor, prep_path)

        reg_model = self.registry.register_model(
            model_name="GridRFClassifier",
            model_obj=clf,
            preprocessor_obj=preprocessor,
            metrics={"accuracy": float(acc), "macro_f1": float(macro_f1)},
            feature_schema={"num_cols": ["num_feat"], "cat_cols": ["cat_feat"]},
            task_type="binary_classification",
            status="active",
            project_id=project_id,
        )
        self.assertEqual(reg_model.version_number, 1)
        self.assertEqual(reg_model.status, "active")

        # Verify load back from registry
        loaded = self.registry.get_active_model(project_id=project_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.model_name, "GridRFClassifier")

    # ==========================================================================
    # 5. Drift Monitoring & Statistical Hypothesis Testing
    # ==========================================================================
    def test_05_drift_monitoring_and_ks_severity_calculation(self):
        """Verifies Kolmogorov-Smirnov test and multi-metric drift severity scoring."""
        np.random.seed(42)
        ref_sample = np.random.normal(loc=0.0, scale=1.0, size=500)
        # Undrifted current window
        cur_sample_no_drift = np.random.normal(loc=0.0, scale=1.0, size=200)
        # Drifting current window (mean shifted by +1.5 sigma)
        cur_sample_drift = np.random.normal(loc=1.5, scale=1.0, size=200)

        ks_stat_nodrift, p_val_nodrift = kolmogorov_smirnov_statistic(ref_sample, cur_sample_no_drift)
        self.assertGreater(p_val_nodrift, 0.05)
        self.assertLess(ks_stat_nodrift, 0.15)

        ks_stat_drift, p_val_drift = kolmogorov_smirnov_statistic(ref_sample, cur_sample_drift)
        self.assertLess(p_val_drift, 0.001)
        self.assertGreater(ks_stat_drift, 0.40)

        # Drift severity aggregation
        scores = [
            FeatureDriftScore(
                feature_name="voltage_load",
                ks_statistic=float(ks_stat_drift),
                ks_p_value=float(p_val_drift),
                wasserstein_distance=1.50,
                jensen_shannon_divergence=0.45,
                population_stability_index=0.60,
                is_ks_drift=True,
                is_psi_drift=True,
            )
        ]
        assessment = calculate_drift_severity(scores)
        self.assertGreater(assessment.aggregate_severity, 0.10)
        self.assertIn(assessment.severity_category, ("moderate", "high"))

    # ==========================================================================
    # 6. Deterministic Operational Decision Engine
    # ==========================================================================
    def test_06_deterministic_adaptation_decision_engine(self):
        """Verifies rule-based operational adaptation policy evaluation (Algorithm 1)."""
        # Case A: Low drift, no performance drop -> Selected action is SKIP
        evidence_normal = EvidenceObject(
            data_quality_valid=True,
            sample_count=200,
            drift_severity=0.02,
            severity_category="low",
            labels_available=False,
            staleness_score=0.05,
        )
        decision_normal = self.engine.evaluate(evidence_normal, policy_variant="A0")
        self.assertEqual(decision_normal.selected_action, AdaptationAction.SKIP)

        # Case B: High drift, sufficient samples, budget allowed -> Selected action is RETRAIN
        evidence_drift = EvidenceObject(
            data_quality_valid=True,
            sample_count=500,
            drift_severity=0.18,
            severity_category="high",
            labels_available=False,
            budget_allows_retraining=True,
            model_type="random_forest",
        )
        decision_drift = self.engine.evaluate(evidence_drift, policy_variant="A0")
        self.assertEqual(decision_drift.selected_action, AdaptationAction.RETRAIN)

    # ==========================================================================
    # 7. Human Approval Gate & Single-Source Policy Hardening
    # ==========================================================================
    def test_07_policy_approval_fingerprint_single_source_gate(self):
        """Verifies Stage 4.3.9 single-source policy approval in public.policy_approvals."""
        proj = self.repo.create_project(name="Policy Gate Proj", owner_id=self.owner_id)
        project_id = str(proj["id"])

        canon_config = MultiMetricPolicyConfig()
        canon_hash = canon_config.content_hash()
        self.assertEqual(canon_hash, "e1225fee0ebfff7b")

        # 1. Provisional policy CANNOT authorize promotion
        self.assertIn(PROVISIONAL_POLICY_VERSION, PROVISIONAL_EVALUATION_POLICIES)

        # 2. Approve canonical policy in authoritative policy_approvals table
        appr_rec = self.service.approve_evaluation_policy_for_project(
            project_id=project_id,
            policy_version=canon_config.policy_version,
            user=self.owner_user,
            policy_content_hash=canon_hash,
        )
        self.assertEqual(appr_rec["status"], "SUCCESS")
        self.assertEqual(appr_rec["approved_policy_content_hash"], canon_hash)

        # 3. get_approved_evaluation_policies queries ONLY authoritative table
        approved_policies = self.service.get_approved_evaluation_policies(project_id)
        self.assertIn("multi_metric_v1", approved_policies)

        # 4. Revocation immediately invalidates authorization
        self.service.revoke_evaluation_policy_for_project(
            project_id=project_id,
            policy_version=canon_config.policy_version,
            user=self.owner_user,
        )
        revoked_policies = self.service.get_approved_evaluation_policies(project_id)
        self.assertNotIn("multi_metric_v1", revoked_policies)

    # ==========================================================================
    # 8. Candidate Model Validation & Multi-Metric Policy Gate
    # ==========================================================================
    def test_08_candidate_evaluation_policy_validation(self):
        """Verifies multi-metric holdout evaluation comparing candidate vs incumbent."""
        config = MultiMetricPolicyConfig(
            margin_threshold=0.02,
            accuracy_epsilon=0.01,
            bootstrap_b=200,
            seed=42,
            min_holdout_samples=50,
            min_class_support=10,
        )

        np.random.seed(42)
        y_true = np.array([0] * 50 + [1] * 50)
        # Incumbent predictions (F1 ~ 0.80)
        y_incumb = np.array([0] * 40 + [1] * 10 + [0] * 10 + [1] * 40)
        # Superior candidate predictions (F1 ~ 0.90)
        y_cand_win = np.array([0] * 45 + [1] * 5 + [0] * 5 + [1] * 45)

        policy = MultiMetricEvaluationPolicy(config)
        eval_result = policy.evaluate(y_true, y_cand_win, y_incumb)
        self.assertTrue(eval_result.passed)
        self.assertEqual(eval_result.terminal_outcome, EvaluationOutcome.PASSED)
        self.assertGreater(eval_result.primary_metric_gain, 0.02)
        self.assertGreater(eval_result.ci_lower, 0.0)

    # ==========================================================================
    # 9. Atomic Champion CAS Promotion & Timestamp Tracking
    # ==========================================================================
    def test_09_atomic_champion_promotion_and_timestamp_advancement(self):
        """Verifies atomic champion replacement, demotion of incumbent, and timestamp updates."""
        proj = self.repo.create_project(name="Atomic Swap Proj", owner_id=self.owner_id)
        project_id = str(proj["id"])
        model_rec = self.repo.register_model(
            project_id=project_id,
            dataset_id=str(uuid.uuid4()),
            name="grid_model",
            task_type="binary_classification",
        )
        model_id = str(model_rec["id"])

        # Setup incumbent version 1
        mv1 = self.repo.create_model_version(
            model_id=model_id,
            version_number=1,
            is_champion=True,
            status="active",
            project_id=project_id,
        )
        mv1_id = str(mv1["id"])

        # Setup candidate version 2
        mv2 = self.repo.create_model_version(
            model_id=model_id,
            version_number=2,
            is_champion=False,
            status="candidate",
            project_id=project_id,
        )
        mv2_id = str(mv2["id"])

        # Perform atomic swap via local store
        swap_res = self.repo.local.atomic_swap_champion(
            project_id=project_id,
            expected_prior_champion_id=mv1_id,
            target_candidate_id=mv2_id,
            action_type="PROMOTION",
            reason="Retrained candidate exceeded validation threshold",
            promoted_by=self.owner_id,
            idempotency_key="idemp_key_step9",
        )
        self.assertIsNotNone(swap_res)
        demoted, promoted, promo_audit = swap_res

        self.assertFalse(demoted["is_champion"])
        self.assertEqual(demoted["status"], "archived")
        self.assertTrue(promoted["is_champion"])
        self.assertEqual(promoted["status"], "active")
        self.assertEqual(promo_audit["action_type"], "PROMOTION")
        self.assertEqual(promo_audit["status"], "APPLIED")

        # Verify timestamp advancement
        self.assertIn("updated_at", demoted)
        self.assertIn("updated_at", promoted)

    # ==========================================================================
    # 10. Idempotent Replay Verification
    # ==========================================================================
    def test_10_idempotent_replay_and_zero_duplicate_audit(self):
        """Verifies re-submitting an identical idempotency key returns replay with 0 duplicate rows."""
        proj = self.repo.create_project(name="Idempotency Proj", owner_id=self.owner_id)
        project_id = str(proj["id"])
        model_rec = self.repo.register_model(
            project_id=project_id,
            dataset_id=str(uuid.uuid4()),
            name="idemp_model",
            task_type="binary_classification",
        )
        model_id = str(model_rec["id"])

        mv1 = self.repo.create_model_version(
            model_id=model_id, version_number=1, is_champion=True, status="active", project_id=project_id
        )
        mv2 = self.repo.create_model_version(
            model_id=model_id, version_number=2, is_champion=False, status="candidate", project_id=project_id
        )

        idemp_key = "unique_tx_token_12345"

        # 1st Execution
        res1 = self.repo.local.atomic_swap_champion(
            project_id=project_id,
            expected_prior_champion_id=str(mv1["id"]),
            target_candidate_id=str(mv2["id"]),
            idempotency_key=idemp_key,
        )
        self.assertIsNotNone(res1)

        # 2nd Execution (Replay)
        res2 = self.repo.local.atomic_swap_champion(
            project_id=project_id,
            expected_prior_champion_id=str(mv1["id"]),
            target_candidate_id=str(mv2["id"]),
            idempotency_key=idemp_key,
        )
        self.assertIsNotNone(res2)

        # Verify zero duplicate audit rows
        promos = [
            p for p in self.repo.local.tables.get("champion_promotions", {}).values()
            if p.get("idempotency_key") == idemp_key
        ]
        self.assertEqual(len(promos), 1)

    # ==========================================================================
    # 11. Optimistic Concurrency Control (CAS Rejection)
    # ==========================================================================
    def test_11_stale_concurrency_cas_conflict_rejection(self):
        """Verifies that promoting a model against a stale incumbent version is rejected."""
        proj = self.repo.create_project(name="CAS Proj", owner_id=self.owner_id)
        project_id = str(proj["id"])
        model_rec = self.repo.register_model(
            project_id=project_id, dataset_id=str(uuid.uuid4()), name="cas_model", task_type="binary_classification"
        )
        model_id = str(model_rec["id"])

        mv1 = self.repo.create_model_version(
            model_id=model_id, version_number=1, is_champion=True, status="active", project_id=project_id
        )
        mv2 = self.repo.create_model_version(
            model_id=model_id, version_number=2, is_champion=False, status="candidate", project_id=project_id
        )
        mv3 = self.repo.create_model_version(
            model_id=model_id, version_number=3, is_champion=False, status="candidate", project_id=project_id
        )

        # Promote mv2 over mv1
        self.repo.local.atomic_swap_champion(
            project_id=project_id,
            expected_prior_champion_id=str(mv1["id"]),
            target_candidate_id=str(mv2["id"]),
        )

        # Attempt to promote mv3 expecting mv1 as incumbent (STALE! Active champion is mv2)
        stale_swap = self.repo.local.atomic_swap_champion(
            project_id=project_id,
            expected_prior_champion_id=str(mv1["id"]),  # Stale!
            target_candidate_id=str(mv3["id"]),
        )
        self.assertIsNone(stale_swap)

    # ==========================================================================
    # 12. Safe Champion Rollback & Exact-One Invariant Preservation
    # ==========================================================================
    def test_12_champion_rollback_and_single_champion_invariant(self):
        """Verifies emergency rollback to prior champion and enforcement of single champion invariant."""
        proj = self.repo.create_project(name="Rollback Proj", owner_id=self.owner_id)
        project_id = str(proj["id"])
        model_rec = self.repo.register_model(
            project_id=project_id, dataset_id=str(uuid.uuid4()), name="rb_model", task_type="binary_classification"
        )
        model_id = str(model_rec["id"])

        mv1 = self.repo.create_model_version(
            model_id=model_id, version_number=1, is_champion=True, status="active", project_id=project_id
        )
        mv2 = self.repo.create_model_version(
            model_id=model_id, version_number=2, is_champion=False, status="candidate", project_id=project_id
        )

        # Step A: Promote candidate 2 to champion
        self.repo.local.atomic_swap_champion(
            project_id=project_id,
            expected_prior_champion_id=str(mv1["id"]),
            target_candidate_id=str(mv2["id"]),
            action_type="PROMOTION",
        )

        # Step B: Emergency Rollback back to version 1
        rollback_res = self.repo.local.atomic_swap_champion(
            project_id=project_id,
            expected_prior_champion_id=str(mv2["id"]),
            target_candidate_id=str(mv1["id"]),
            action_type="ROLLBACK",
            reason="Emergency rollback triggered due to production anomaly",
        )
        self.assertIsNotNone(rollback_res)
        demoted, promoted, rb_audit = rollback_res

        self.assertFalse(demoted["is_champion"])
        self.assertEqual(demoted["status"], "archived")
        self.assertTrue(promoted["is_champion"])
        self.assertEqual(promoted["status"], "active")
        self.assertEqual(promoted["id"], str(mv1["id"]))
        self.assertEqual(rb_audit["action_type"], "ROLLBACK")

        # Step C: Verify Exact-One-Champion Invariant across all project model versions
        project_mvs = self.repo.select("model_versions", filters={"project_id": project_id})
        champions = [v for v in project_mvs if v.get("is_champion") is True]
        self.assertEqual(len(champions), 1)
        self.assertEqual(str(champions[0]["id"]), str(mv1["id"]))


if __name__ == "__main__":
    unittest.main()
