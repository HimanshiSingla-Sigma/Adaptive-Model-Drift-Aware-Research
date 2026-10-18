"""Unit tests for the authoritative deterministic AMDA decision engine and candidate validation."""

import unittest
import sys
from pathlib import Path

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.policy.actions import AdaptationAction
from amda.policy.models import EvidenceObject, PolicyDecision
from amda.policy.engine import AMDAEngine
from amda.policy.candidate_validation import validate_candidate_model
from amda.policy.compatibility import is_model_update_compatible


class TestAdaptationPolicy(unittest.TestCase):
    """Verifies Algorithm 1 priority rules, model compatibility gates, and ablations."""

    def setUp(self):
        self.engine = AMDAEngine(
            theta_1=0.05,
            theta_2=0.10,
            tau_perf_moderate=0.05,
            tau_perf_severe=0.10,
            lambda_cost=0.50,
        )

    def test_gate1_data_quality_invalid_forces_skip(self):
        """Invalid data quality or small sample count forces SKIP."""
        evidence = EvidenceObject(
            data_quality_valid=False,
            sample_count=100,
            drift_severity=0.25,  # High drift, but data is bad
        )
        decision = self.engine.evaluate(evidence)
        self.assertEqual(decision.selected_action, AdaptationAction.SKIP)
        self.assertIn("Data quality invalid", decision.decision_reason)

    def test_gate1_insufficient_samples_forces_skip(self):
        evidence = EvidenceObject(
            data_quality_valid=True,
            sample_count=20,  # Below min threshold 50
            drift_severity=0.25,
        )
        decision = self.engine.evaluate(evidence)
        self.assertEqual(decision.selected_action, AdaptationAction.SKIP)
        self.assertIn("insufficient", decision.decision_reason)

    def test_gate2_stable_distribution_and_performance_selects_skip(self):
        """When drift is negligible and performance is stable, incumbent is retained (SKIP)."""
        evidence = EvidenceObject(
            data_quality_valid=True,
            sample_count=200,
            drift_severity=0.02,  # < theta_1 (0.05)
            labels_available=True,
            performance_degradation=0.01,  # < tau_perf (0.05)
        )
        decision = self.engine.evaluate(evidence)
        self.assertEqual(decision.selected_action, AdaptationAction.SKIP)
        self.assertIn("stable", decision.decision_reason.lower())

    def test_gate3_concept_recurrence_selects_reuse(self):
        """When a recurring historical concept is matched with high similarity, REUSE is chosen."""
        evidence = EvidenceObject(
            data_quality_valid=True,
            sample_count=200,
            drift_severity=0.12,  # High drift
            has_compatible_historical_concept=True,
            historical_concept_id="concept_cluster_7",
            historical_concept_similarity=0.92,
        )
        decision = self.engine.evaluate(evidence)
        self.assertEqual(decision.selected_action, AdaptationAction.REUSE)
        self.assertIn("REUSE", decision.decision_reason)

    def test_gate3_ablation_a1_ignores_reuse(self):
        """Under Ablation A1 (No Reuse), historical concept matches are ignored and RETRAIN is triggered."""
        evidence = EvidenceObject(
            data_quality_valid=True,
            sample_count=200,
            drift_severity=0.15,  # High drift
            has_compatible_historical_concept=True,
            historical_concept_id="concept_cluster_7",
            historical_concept_similarity=0.92,
        )
        decision = self.engine.evaluate(evidence, policy_variant="A1")
        self.assertEqual(decision.selected_action, AdaptationAction.RETRAIN)

    def test_gate4_moderate_drift_with_sgd_selects_update(self):
        """When drift is moderate (0.05 <= S < 0.10) and model is update-compatible, UPDATE is selected."""
        evidence = EvidenceObject(
            data_quality_valid=True,
            sample_count=200,
            drift_severity=0.07,  # Moderate drift
            model_type="SGDClassifier",
            supports_incremental_update=True,
            labels_available=True,
        )
        decision = self.engine.evaluate(evidence)
        self.assertEqual(decision.selected_action, AdaptationAction.UPDATE)
        self.assertIn("Incremental learning supported", decision.decision_reason)

    def test_gate4_rf_incompatibility_blocks_update(self):
        """Random Forest does not support partial_fit; UPDATE must be rejected and not selected."""
        self.assertFalse(is_model_update_compatible("RandomForestClassifier"))

        evidence = EvidenceObject(
            data_quality_valid=True,
            sample_count=200,
            drift_severity=0.07,  # Moderate drift
            model_type="RandomForestClassifier",
            supports_incremental_update=False,  # Enforces tree incompatibility
        )
        decision = self.engine.evaluate(evidence)
        # Moderate drift without update capability falls back to SKIP (or RETRAIN if severe)
        self.assertNotEqual(decision.selected_action, AdaptationAction.UPDATE)
        self.assertIn("UPDATE", decision.rejected_reasons)

    def test_gate5_severe_drift_selects_retrain(self):
        """When drift severity is high (S >= 0.10), RETRAIN is selected."""
        evidence = EvidenceObject(
            data_quality_valid=True,
            sample_count=200,
            drift_severity=0.18,  # Severe drift
            model_type="RandomForestClassifier",
            supports_incremental_update=False,
            budget_allows_retraining=True,
        )
        decision = self.engine.evaluate(evidence)
        self.assertEqual(decision.selected_action, AdaptationAction.RETRAIN)
        self.assertIn("Full retraining justified", decision.decision_reason)

    def test_baseline_b0_always_skips(self):
        """Baseline B0 (No Adaptation) always returns SKIP regardless of drift."""
        evidence = EvidenceObject(
            data_quality_valid=True,
            sample_count=200,
            drift_severity=0.85,
        )
        decision = self.engine.evaluate(evidence, policy_variant="B0")
        self.assertEqual(decision.selected_action, AdaptationAction.SKIP)
        self.assertIn("B0", decision.decision_reason)

    def test_baseline_b2_drift_triggered_retraining(self):
        """Baseline B2 retrains whenever S >= theta_1 (0.05)."""
        evidence_drift = EvidenceObject(
            data_quality_valid=True,
            sample_count=200,
            drift_severity=0.06,
        )
        decision_drift = self.engine.evaluate(evidence_drift, policy_variant="B2")
        self.assertEqual(decision_drift.selected_action, AdaptationAction.RETRAIN)

        evidence_nodrift = EvidenceObject(
            data_quality_valid=True,
            sample_count=200,
            drift_severity=0.03,
        )
        decision_nodrift = self.engine.evaluate(evidence_nodrift, policy_variant="B2")
        self.assertEqual(decision_nodrift.selected_action, AdaptationAction.SKIP)


class TestCandidateValidation(unittest.TestCase):
    """Verifies the holdout promotion gate and gain margins."""

    def test_validation_passes_with_sufficient_gain(self):
        baseline = {"f1": 0.80}
        candidate = {"f1": 0.83}  # Gain = +0.03 >= 0.01

        passed, reasons, details = validate_candidate_model(
            candidate_metrics=candidate,
            baseline_metrics=baseline,
            primary_metric="f1",
            min_gain_margin=0.01,
            higher_is_better=True,
        )
        self.assertTrue(passed)
        self.assertEqual(len(reasons), 0)
        self.assertAlmostEqual(details["gain"], 0.03, places=2)

    def test_validation_fails_when_gain_below_margin(self):
        baseline = {"f1": 0.80}
        candidate = {"f1": 0.804}  # Gain = +0.004 < 0.01

        passed, reasons, details = validate_candidate_model(
            candidate_metrics=candidate,
            baseline_metrics=baseline,
            primary_metric="f1",
            min_gain_margin=0.01,
            higher_is_better=True,
        )
        self.assertFalse(passed)
        self.assertEqual(len(reasons), 1)
        self.assertIn("below required margin", reasons[0])

    def test_validation_passes_when_no_baseline(self):
        candidate = {"f1": 0.85}
        passed, reasons, details = validate_candidate_model(
            candidate_metrics=candidate,
            baseline_metrics={},
            primary_metric="f1",
        )
        self.assertTrue(passed)


if __name__ == "__main__":
    unittest.main()
