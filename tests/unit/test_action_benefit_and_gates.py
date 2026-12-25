"""U16 action-specific benefit and U17 promotion gates (protocol_v1_1.yaml)."""

from __future__ import annotations
import unittest

import numpy as np

from amda.policy.action_benefit import RecoveryHistory
from amda.policy.amda_policy import DecisionState, PolicyConfig, decide
from amda.services.candidate_evaluation_policy import EVALUATION_POLICIES, MultiMetricEvaluationPolicy, active_policy_config
from amda.services.promotion_gates import error_counts, evaluate_gate


def _state(loss: float, rho=None) -> DecisionState:
    return DecisionState(
        drift_score=0.02, severity_category="low", sample_count=200, max_missingness_delta=0.0, labels_available=True,
        labelled_count=200, labelled_class_count=2, champion_degradation=loss, champion_model_type="SGDClassifier",
        degradation_quantiles=(loss,) * 101, recovery_fractions=rho)


class RecoveryHistoryTest(unittest.TestCase):
    def test_cold_start_is_one(self):
        self.assertEqual(dict(RecoveryHistory().fractions(5)), {"REUSE": 1.0, "UPDATE": 1.0, "RETRAIN": 1.0})

    def test_known_value(self):
        h = RecoveryHistory(prior_strength=1, decay=0.5, tau=0.1)
        h.record("UPDATE", observed_at=3, predicted=0.2, realised=0.05)
        self.assertAlmostEqual(h.fraction("UPDATE", 3), (0.1 + 0.05) / (0.1 + 0.2))
        self.assertAlmostEqual(h.fraction("UPDATE", 4), (0.1 + 0.025) / (0.1 + 0.1))   # weight halves per batch
        self.assertEqual(h.fraction("RETRAIN", 4), 1.0)

    def test_future_outcomes_are_not_used(self):
        h = RecoveryHistory()
        h.record("RETRAIN", observed_at=9, predicted=0.2, realised=0.0)
        self.assertEqual(h.fraction("RETRAIN", 8), 1.0)

    def test_clipped_to_unit_interval(self):
        h = RecoveryHistory(decay=1.0)
        h.record("UPDATE", 0, 0.1, -5.0)
        h.record("RETRAIN", 0, 0.1, 5.0)
        self.assertEqual((h.fraction("UPDATE", 1), h.fraction("RETRAIN", 1)), (0.0, 1.0))


class ActionSpecificDecisionTest(unittest.TestCase):
    def test_no_fractions_or_all_ones_is_the_previous_rule(self):
        ones = (("UPDATE", 1.0), ("RETRAIN", 1.0))
        a, b = decide(_state(0.2), PolicyConfig()), decide(_state(0.2, ones), PolicyConfig())
        self.assertEqual((a.selected_action, a.utility_scores), ("UPDATE", b.utility_scores))

    def test_retrain_wins_when_updates_do_not_recover(self):
        out = decide(_state(0.2, (("UPDATE", 0.2), ("RETRAIN", 0.9))), PolicyConfig())
        self.assertEqual(out.selected_action, "RETRAIN")
        self.assertAlmostEqual(out.benefit_lower_bounds["UPDATE"], 0.04)

    def test_nothing_recovers_means_skip(self):
        out = decide(_state(0.3, (("UPDATE", 0.0), ("RETRAIN", 0.0))), PolicyConfig())
        self.assertEqual(out.selected_action, "SKIP")
        self.assertEqual(out.confidence_by_action["RETRAIN"], 0.0)


class GateTest(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(0)
        self.y = np.tile([0, 1], 150)
        self.noisy = lambda share: np.where(rng.random(300) < share, 1 - self.y, self.y)

    def test_clear_improvement_passes_and_clear_regression_fails(self):
        good, bad = self.noisy(0.05), self.noisy(0.40)
        for g in ("G1", "G2", "G3", "G4", "G5"):
            self.assertTrue(evaluate_gate(g, self.y, good, bad).passed, g)
            self.assertFalse(evaluate_gate(g, self.y, bad, good).passed, g)
        self.assertTrue(evaluate_gate("G0", self.y, bad, good).passed)

    def test_identical_models(self):
        p = self.noisy(0.2)
        self.assertEqual({g: evaluate_gate(g, self.y, p, p).passed for g in ("G1", "G2", "G3", "G4")},
                         {"G1": False, "G2": False, "G3": True, "G4": False})

    def test_small_holdout_noise_blocks_g1_but_not_g4(self):
        """One lost row of a 12-row class breaks the 0.03 recall floor although it is no evidence of a regression."""
        y = np.array([0] * 56 + [1] * 12)
        cand, inc = y.copy(), y.copy()
        inc[:25] = 1
        cand[-1] = 0
        self.assertEqual(evaluate_gate("G1", y, cand, inc).reason, "REJECTED_GUARDRAIL_REGRESSION")
        self.assertTrue(evaluate_gate("G4", y, cand, inc).passed)

    def test_g4_blocks_a_significant_class_regression(self):
        y = np.tile([0, 1], 150)
        inc, cand = y.copy(), y.copy()
        inc[y == 0] = np.where(np.arange(150) < 90, 1, 0)      # incumbent loses 60% of class 0
        cand[y == 1] = np.where(np.arange(150) < 30, 0, 1)     # candidate is better overall but loses 20% of class 1
        self.assertEqual(evaluate_gate("G4", y, cand, inc).reason, "significant_recall_regression")

    def test_too_little_data_is_never_promoted(self):
        y = np.array([0, 1] * 8)
        for g in ("G1", "G2", "G3", "G4", "G5"):
            self.assertFalse(evaluate_gate(g, y, y, 1 - y).passed)

    def test_platform_gate_is_the_evaluated_g2(self):
        """macro_f1_v2, which the platform runs, must decide exactly like G2, which the study selected."""
        policy = MultiMetricEvaluationPolicy(active_policy_config())
        self.assertEqual(policy.config.policy_version, "macro_f1_v2")
        seen = set()
        for seed in range(60):
            rng = np.random.default_rng(seed)
            y = rng.integers(0, 2, 70)
            c, i = (np.where(rng.random(70) < e, 1 - y, y) for e in (rng.uniform(.05, .4), rng.uniform(.05, .5)))
            passed = policy.evaluate(y, c, i).passed
            self.assertEqual(passed, evaluate_gate("G2", y, c, i).passed, seed)
            seen.add(passed)
        self.assertEqual(seen, {True, False})

    def test_gate_overrides_change_the_fingerprint(self):
        self.assertEqual(active_policy_config({}).content_hash(), EVALUATION_POLICIES["macro_f1_v2"].content_hash())
        self.assertNotEqual(active_policy_config({"margin_threshold": 0.0}).content_hash(), active_policy_config().content_hash())
        self.assertEqual(EVALUATION_POLICIES["multi_metric_v1"].content_hash(), "e1225fee0ebfff7b", "old approvals stay valid")

    def test_error_counts(self):
        self.assertEqual(error_counts([(True, .1), (False, .1), (True, -.1), (False, -.1), (False, 0.0)]), (2, 1, 2, 1))


if __name__ == "__main__":
    unittest.main()
