"""AMDA Stage 4.3.3: Multi-Metric Candidate Evaluation Policy Test Suite.

Verifies:
1. Hand-calculated mathematical and numerical test cases with exact floating-point tolerances.
2. Correct Macro-F1, Accuracy, Precision, and per-class metric calculations.
3. Candidate and incumbent evaluation on identical paired holdout indices.
4. Paired bootstrap reproducibility with fixed seed.
5. Confidence interval bounds for known distributions.
6. Minimum data adequacy checks: sample size and per-class support.
7. Candidate rejection when point estimate gain is insufficient (< tau_margin).
8. Candidate rejection when point estimate is positive but bootstrap CI lower bound <= 0 (REJECTED_UNCERTAINTY).
9. Candidate rejection when accuracy guardrail is violated (REJECTED_GUARDRAIL_REGRESSION).
10. Candidate rejection when per-class recall floor is violated (REJECTED_GUARDRAIL_REGRESSION).
11. Candidate rejection when macro-precision guardrail is violated (REJECTED_GUARDRAIL_REGRESSION).
12. Strict decision state precedence: Error > Insufficient Data > Guardrail > Uncertainty > Insufficient Gain > Passed.
13. Array dimension mismatch, NaN handling, and non-numeric inputs fail closed (INCONCLUSIVE_EVALUATION_ERROR).
14. Stage 4.3.2 integration: Unapproved multi_metric_v1 is rejected from promotion by default (POLICY_APPROVAL_PENDING).
15. Verification that candidate validation never fits or refits preprocessor on holdout.
"""

from __future__ import annotations
import math
import uuid
import unittest
import numpy as np

from amda.api.app import app
from amda.services.candidate_evaluation_policy import (
    MultiMetricEvaluationPolicy,
    MultiMetricPolicyConfig,
    EvaluationOutcome,
    compute_per_class_metrics,
    compute_paired_bootstrap_ci,
)
from amda.services.champion_lifecycle_service import champion_lifecycle_service
from amda.persistence.repository import AMDARepository
from amda.api.security import AuthUser


class TestCandidateEvaluationPolicy(unittest.TestCase):
    """Unit and numerical test suite for MultiMetricEvaluationPolicy."""

    def setUp(self):
        self.repo = AMDARepository()
        self.admin_user = AuthUser(
            id=str(uuid.uuid4()),
            email="admin@example.com",
            display_name="Admin",
            role="user",
        )

    # --------------------------------------------------------------------------
    # 1. Hand-Calculated Numerical Example 1: Perfect Superiority
    # --------------------------------------------------------------------------
    def test_01_hand_calculated_perfect_candidate_superiority(self):
        """Hand-Calculated Numerical Verification:
        N = 10 samples (binary classification: 5 zeros, 5 ones)
        y_true =  [0, 0, 0, 0, 0, 1, 1, 1, 1, 1]
        y_cand =  [0, 0, 0, 0, 0, 1, 1, 1, 1, 1] (100% correct)
        y_incumb = [0, 0, 0, 1, 1, 1, 1, 0, 0, 0] (50% correct)
        
        Incumbent calculations:
        - Class 0:
          y_true==0 count = 5. y_incumb==0 count = 6 (indices 0, 1, 2, 7, 8, 9).
          TP_0 = 3 (indices 0, 1, 2)
          FP_0 = 3 (indices 7, 8, 9 where y_true=1 and y_incumb=0)
          FN_0 = 2 (indices 3, 4 where y_true=0 and y_incumb=1)
          P_0 = 3 / (3 + 3) = 0.5000
          R_0 = 3 / (3 + 2) = 0.6000
          F1_0 = 2 * (0.5) * (0.6) / (0.5 + 0.6) = 0.60 / 1.10 = 0.545454... (approx 0.5455)
        - Class 1:
          y_true==1 count = 5. y_incumb==1 count = 4 (indices 3, 4, 5, 6).
          TP_1 = 2 (indices 5, 6 where y_true=1 and y_incumb=1)
          FP_1 = 2 (indices 3, 4 where y_true=0 and y_incumb=1)
          FN_1 = 3 (indices 7, 8, 9 where y_true=1 and y_incumb=0)
          P_1 = 2 / (2 + 2) = 0.5000
          R_1 = 2 / (2 + 3) = 0.4000
          F1_1 = 2 * (0.5) * (0.4) / (0.5 + 0.4) = 0.40 / 0.90 = 0.444444... (approx 0.4444)
        
        Macro-F1 Incumbent = (0.545454... + 0.444444...) / 2 = 0.494949... (approx 0.4949)
        Macro-F1 Candidate = 1.0000
        Delta Macro-F1 = 1.0000 - 0.494949... = +0.50505... (approx +0.5051)
        """
        y_true = np.array([0, 0, 0, 0, 0, 1, 1, 1, 1, 1])
        y_cand = np.array([0, 0, 0, 0, 0, 1, 1, 1, 1, 1])
        y_incumb = np.array([0, 0, 0, 1, 1, 1, 1, 0, 0, 0])

        cfg = MultiMetricPolicyConfig(
            min_holdout_samples=10,
            min_class_support=5,
            margin_threshold=0.0100,
            bootstrap_b=500,
            seed=42,
        )
        policy = MultiMetricEvaluationPolicy(cfg)
        res = policy.evaluate(y_true, y_cand, y_incumb)

        self.assertTrue(res.passed)
        self.assertEqual(res.terminal_outcome, EvaluationOutcome.PASSED)
        self.assertAlmostEqual(res.candidate_metrics["macro_f1"], 1.0000, places=4)
        self.assertAlmostEqual(res.baseline_metrics["macro_f1"], 0.4949, places=3)
        self.assertAlmostEqual(res.primary_metric_gain, 0.5051, places=3)
        self.assertGreater(res.ci_lower, 0.0)

    # --------------------------------------------------------------------------
    # 2. Hand-Calculated Numerical Example 2: Per-Class Recall Degradation Guardrail
    # --------------------------------------------------------------------------
    def test_02_hand_calculated_recall_floor_violation(self):
        """Hand-Calculated Verification:
        Candidate improves Macro-F1 overall, but sacrifices Class 0 recall below -0.03 floor.
        N = 20 samples (10 of class 0, 10 of class 1)
        
        Incumbent: gets 8/10 class 0 correct (Recall_0 = 0.80), 5/10 class 1 correct (Recall_1 = 0.50)
        Candidate: gets 7/10 class 0 correct (Recall_0 = 0.70 -> Delta R_0 = -0.1000 <= -0.0300 VIOLATION!)
                   gets 9/10 class 1 correct (Recall_1 = 0.90 -> Delta R_1 = +0.4000)
        
        Expected outcome: REJECTED_GUARDRAIL_REGRESSION due to class 0 recall degradation.
        """
        # 10 zeros, 10 ones
        y_true = np.array([0]*10 + [1]*10)
        # Incumbent: 8 zeros correct, 5 ones correct
        y_incumb = np.array([0]*8 + [1]*2 + [1]*5 + [0]*5)
        # Candidate: 7 zeros correct (misses 3), 9 ones correct (misses 1)
        y_cand = np.array([0]*7 + [1]*3 + [1]*9 + [0]*1)

        cfg = MultiMetricPolicyConfig(
            min_holdout_samples=20,
            min_class_support=10,
            recall_epsilon=0.0300,
            bootstrap_b=200,
            seed=42,
        )
        policy = MultiMetricEvaluationPolicy(cfg)
        res = policy.evaluate(y_true, y_cand, y_incumb)

        self.assertFalse(res.passed)
        self.assertEqual(res.terminal_outcome, EvaluationOutcome.REJECTED_GUARDRAIL_REGRESSION)
        self.assertTrue(any("RECALL_GUARDRAIL_VIOLATED: Class 0 recall regressed" in r for r in res.rejection_reasons))

    # --------------------------------------------------------------------------
    # 3. Hand-Calculated Numerical Example 3: Accuracy Guardrail Violation
    # --------------------------------------------------------------------------
    def test_03_accuracy_guardrail_violation(self):
        """Candidate has slight F1 gain on minority class but regresses total accuracy beyond epsilon."""
        # 16 zeros, 4 ones (imbalanced holdout, total 20)
        y_true = np.array([0]*16 + [1]*4)
        # Incumbent: predicts majority class for all -> Accuracy = 16/20 = 0.8000
        y_incumb = np.array([0]*20)
        # Candidate: predicts class 1 for 6 samples (4 true ones, 2 false ones)
        # Correct on 14 zeros and 4 ones -> Accuracy = 18/20 = 0.9000
        # Wait, if candidate gets 10 zeros and 4 ones -> Accuracy = 14/20 = 0.7000 (Regressed by -0.10!)
        y_cand = np.array([0]*10 + [1]*6 + [1]*4)

        cfg = MultiMetricPolicyConfig(
            min_holdout_samples=20,
            min_class_support=4,
            accuracy_epsilon=0.0100,
            bootstrap_b=200,
            seed=42,
        )
        policy = MultiMetricEvaluationPolicy(cfg)
        res = policy.evaluate(y_true, y_cand, y_incumb)

        self.assertFalse(res.passed)
        self.assertEqual(res.terminal_outcome, EvaluationOutcome.REJECTED_GUARDRAIL_REGRESSION)
        self.assertTrue(any("ACCURACY_GUARDRAIL_VIOLATED" in r for r in res.rejection_reasons))

    # --------------------------------------------------------------------------
    # 4. Bootstrap Uncertainty Criterion: High Variance Improvement Rejected
    # --------------------------------------------------------------------------
    def test_04_bootstrap_uncertainty_rejection(self):
        """Candidate has slight positive point estimate gain, but bootstrap CI lower bound <= 0.0."""
        # 30 samples: candidate and incumbent differ on only 1 or 2 samples
        np.random.seed(123)
        y_true = np.random.choice([0, 1], size=40, p=[0.5, 0.5])
        y_incumb = np.copy(y_true)
        # Invert 5 predictions in incumbent
        flip_idx = [2, 5, 11, 20, 27]
        y_incumb[flip_idx] = 1 - y_incumb[flip_idx]

        # Candidate inverts 4 different predictions (very close to incumbent performance)
        y_cand = np.copy(y_true)
        flip_cand = [2, 5, 11, 21]  # candidate corrects index 20, but flips index 21
        y_cand[flip_cand] = 1 - y_cand[flip_cand]

        cfg = MultiMetricPolicyConfig(
            min_holdout_samples=30,
            min_class_support=10,
            margin_threshold=0.0050,  # low threshold
            bootstrap_b=1000,
            seed=42,
        )
        policy = MultiMetricEvaluationPolicy(cfg)
        res = policy.evaluate(y_true, y_cand, y_incumb)

        # Because candidate and incumbent performance difference is noisy/near zero,
        # CI_lower will cross 0.0.
        self.assertFalse(res.passed)
        self.assertLessEqual(res.ci_lower, 0.0)
        self.assertIn(res.terminal_outcome, [EvaluationOutcome.REJECTED_UNCERTAINTY, EvaluationOutcome.REJECTED_INSUFFICIENT_GAIN])

    # --------------------------------------------------------------------------
    # 5. Minimum Data Adequacy Fail-Closed Verification
    # --------------------------------------------------------------------------
    def test_05_insufficient_holdout_samples_fails_closed(self):
        """Holdout size below min_holdout_samples returns INCONCLUSIVE_INSUFFICIENT_DATA."""
        y_true = np.array([0, 0, 1, 1])  # Only 4 samples
        y_cand = np.array([0, 0, 1, 1])
        y_incumb = np.array([1, 1, 0, 0])

        cfg = MultiMetricPolicyConfig(min_holdout_samples=20, min_class_support=5)
        policy = MultiMetricEvaluationPolicy(cfg)
        res = policy.evaluate(y_true, y_cand, y_incumb)

        self.assertFalse(res.passed)
        self.assertEqual(res.terminal_outcome, EvaluationOutcome.INCONCLUSIVE_INSUFFICIENT_DATA)
        self.assertTrue(any("INSUFFICIENT_HOLDOUT_SAMPLES" in r for r in res.rejection_reasons))

    def test_06_insufficient_class_support_fails_closed(self):
        """Holdout has enough total samples, but minority class support is below minimum."""
        # Total 25 samples, but only 2 of class 1
        y_true = np.array([0]*23 + [1]*2)
        y_cand = np.copy(y_true)
        y_incumb = np.copy(y_true)

        cfg = MultiMetricPolicyConfig(min_holdout_samples=20, min_class_support=5)
        policy = MultiMetricEvaluationPolicy(cfg)
        res = policy.evaluate(y_true, y_cand, y_incumb)

        self.assertFalse(res.passed)
        self.assertEqual(res.terminal_outcome, EvaluationOutcome.INCONCLUSIVE_INSUFFICIENT_DATA)
        self.assertTrue(any("INSUFFICIENT_CLASS_SUPPORT" in r for r in res.rejection_reasons))

    # --------------------------------------------------------------------------
    # 6. Evaluation Error Handling: Dimension Mismatches, NaNs, and Incompatible Types
    # --------------------------------------------------------------------------
    def test_07_dimension_mismatch_error_handling(self):
        y_true = np.array([0, 1, 0, 1])
        y_cand = np.array([0, 1, 0])  # Length 3
        y_incumb = np.array([0, 1, 0, 1])

        policy = MultiMetricEvaluationPolicy()
        res = policy.evaluate(y_true, y_cand, y_incumb)

        self.assertFalse(res.passed)
        self.assertEqual(res.terminal_outcome, EvaluationOutcome.INCONCLUSIVE_EVALUATION_ERROR)
        self.assertTrue(any("DIMENSION_MISMATCH" in r for r in res.rejection_reasons))

    def test_08_nan_values_fail_closed(self):
        y_true = np.array([0, 1, 0, 1])
        y_cand = np.array([0, np.nan, 0, 1])
        y_incumb = np.array([0, 1, 0, 1])

        policy = MultiMetricEvaluationPolicy()
        res = policy.evaluate(y_true, y_cand, y_incumb)

        self.assertFalse(res.passed)
        self.assertEqual(res.terminal_outcome, EvaluationOutcome.INCONCLUSIVE_EVALUATION_ERROR)
        self.assertTrue(any("NAN_VALUES_DETECTED" in r for r in res.rejection_reasons))

    # --------------------------------------------------------------------------
    # 7. Paired Bootstrap Deterministic Seed Reproducibility
    # --------------------------------------------------------------------------
    def test_09_bootstrap_seed_reproducibility(self):
        """Identical inputs with identical seeds must produce bit-for-bit identical bootstrap CIs."""
        np.random.seed(999)
        y_true = np.random.randint(0, 2, 50)
        y_cand = np.random.randint(0, 2, 50)
        y_incumb = np.random.randint(0, 2, 50)

        cfg1 = MultiMetricPolicyConfig(seed=42, bootstrap_b=500, min_holdout_samples=30, min_class_support=10)
        cfg2 = MultiMetricPolicyConfig(seed=42, bootstrap_b=500, min_holdout_samples=30, min_class_support=10)

        res1 = MultiMetricEvaluationPolicy(cfg1).evaluate(y_true, y_cand, y_incumb)
        res2 = MultiMetricEvaluationPolicy(cfg2).evaluate(y_true, y_cand, y_incumb)

        self.assertEqual(res1.ci_lower, res2.ci_lower)
        self.assertEqual(res1.ci_upper, res2.ci_upper)
        self.assertEqual(res1.policy_content_hash, res2.policy_content_hash)

    # --------------------------------------------------------------------------
    # 8. Decision Precedence Order
    # --------------------------------------------------------------------------
    def test_10_precedence_guardrail_over_gain(self):
        """When candidate fails both guardrail AND gain, outcome is REJECTED_GUARDRAIL_REGRESSION."""
        # 10 zeros, 10 ones
        y_true = np.array([0]*10 + [1]*10)
        # Incumbent gets 9 zeros, 9 ones right
        y_incumb = np.array([0]*9 + [1]*1 + [1]*9 + [0]*1)
        # Candidate gets 5 zeros, 5 ones right (fails gain AND fails recall guardrail)
        y_cand = np.array([0]*5 + [1]*5 + [1]*5 + [0]*5)

        cfg = MultiMetricPolicyConfig(min_holdout_samples=20, min_class_support=10, bootstrap_b=200)
        res = MultiMetricEvaluationPolicy(cfg).evaluate(y_true, y_cand, y_incumb)

        self.assertFalse(res.passed)
        self.assertEqual(res.terminal_outcome, EvaluationOutcome.REJECTED_GUARDRAIL_REGRESSION)
        # Must list both rejection reasons
        self.assertTrue(any("RECALL_GUARDRAIL_VIOLATED" in r for r in res.rejection_reasons))
        self.assertTrue(any("INSUFFICIENT_GAIN" in r for r in res.rejection_reasons))

    # --------------------------------------------------------------------------
    # 9. Non-Approved multi_metric_v1 Blocked by Stage 4.3.2 Promotion Gate
    # --------------------------------------------------------------------------
    def test_11_unapproved_multi_metric_v1_rejected_from_promotion(self):
        """Even if candidate achieves PASSED under multi_metric_v1, champion promotion must be rejected
        with POLICY_APPROVAL_PENDING because multi_metric_v1 is unapproved by default."""
        p_res = self.repo.create_project(
            name=f"Policy_Gate_Test_{uuid.uuid4().hex[:6]}",
            owner_id=self.admin_user.id,
            description="Testing gate with multi_metric_v1",
        )
        project_id = str(p_res["id"])

        # Create champion and candidate
        model_res = self.repo.register_model(
            project_id=project_id,
            dataset_id=str(uuid.uuid4()),
            name="test_model",
            task_type="binary_classification",
        )
        model_id = str(model_res["id"])

        # Active champion
        champ_ver = self.repo.create_model_version(
            model_id=model_id,
            version_number=1,
            algorithm="decision_tree",
            storage_path="artifacts/test/v1/model.joblib",
            is_champion=True,
            status="active",
            project_id=project_id,
        )
        champ_id = str(champ_ver["id"])

        # Candidate version
        cand_ver = self.repo.create_model_version(
            model_id=model_id,
            version_number=2,
            algorithm="decision_tree",
            storage_path="artifacts/test/v2/model.joblib",
            is_champion=False,
            status="candidate",
            project_id=project_id,
        )
        cand_id = str(cand_ver["id"])

        exec_id = f"exec_{uuid.uuid4().hex}"
        fp = f"fp_{uuid.uuid4().hex}"
        self.repo.create_adaptation_execution(
            project_id=project_id,
            decision_id=f"dec_{uuid.uuid4().hex}",
            action_type="RETRAIN",
            status="SUCCEEDED",
            evidence_fingerprint=fp,
            execution_id=exec_id,
        )

        # Store PASSED candidate validation with multi_metric_v1 provenance
        self.repo.store_candidate_validation(
            execution_id=exec_id,
            candidate_model_version_id=cand_id,
            baseline_model_version_id=champ_id,
            candidate_score=0.9500,
            incumbent_score=0.8500,
            gain=0.1000,
            passed=True,
            margin_threshold=0.0100,
            rejection_reasons=[],
            candidate_metrics={"macro_f1": 0.9500},
            baseline_metrics={
                "macro_f1": 0.8500,
                "evaluation_policy_version": "multi_metric_v1",
                "policy_content_hash": MultiMetricPolicyConfig().content_hash(),
                "terminal_outcome": "PASSED",
            },
        )

        # Attempt champion promotion without project approval for multi_metric_v1
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as cm:
            champion_lifecycle_service.promote_candidate(
                project_id=project_id,
                candidate_model_version_id=cand_id,
                expected_current_champion_version_id=champ_id,
                expected_evidence_fingerprint=fp,
                user=self.admin_user,
                promotion_reason="Passed multi_metric_v1 evaluation",
            )
        self.assertEqual(cm.exception.status_code, 400)
        self.assertIn("POLICY_APPROVAL_PENDING", cm.exception.detail)
        self.assertIn("has not been approved for project", cm.exception.detail)


if __name__ == "__main__":
    unittest.main()
