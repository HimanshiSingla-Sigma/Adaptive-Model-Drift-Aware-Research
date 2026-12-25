"""Deterministic tests for the unified AMDA policy v1.1 and null-calibrated severity thresholds."""

from __future__ import annotations
import unittest
from dataclasses import replace

import numpy as np

from amda.policy.amda_policy import (
    DecisionState,
    HistoricalCandidate,
    PolicyConfig,
    decide,
    evaluate_variant,
    load_policy_config,
)
from amda.monitoring.calibration import calibrated_severity_thresholds
from amda.monitoring.drift_metrics import calculate_feature_drift


def _q(center: float, spread: float = 0.0) -> tuple:
    """Bootstrap quantiles (0..100th pct) with median `center` and 5th percentile `center - spread`."""
    return tuple(float(v) for v in np.interp(np.arange(101), [0, 5, 50, 95, 100],
                                             [center - 2 * spread, center - spread, center, center + spread, center + 2 * spread]))


def _state(**kw) -> DecisionState:
    if "degradation_quantiles" not in kw and kw.get("champion_degradation", 0.0) is not None:
        kw["degradation_quantiles"] = _q(kw.get("champion_degradation", 0.0))  # certain evidence by default
    base = dict(
        drift_score=0.02, severity_category="low", sample_count=200, max_missingness_delta=0.0,
        labels_available=True, labelled_count=200, labelled_class_count=2, champion_degradation=0.0,
        champion_model_type="RandomForestClassifier",
    )
    base.update(kw)
    return DecisionState(**base)


def _hist(gain: float, distance: float = 0.01, threshold: float = 0.08, **kw) -> HistoricalCandidate:
    base = dict(
        model_version_id="hist_v1", regime_distance=distance, regime_threshold=threshold,
        schema_compatible=True, artifacts_loadable=True, measured_macro_f1=0.80 + gain,
        absolute_gain=gain, created_at="2026-10-01", gain_quantiles=_q(gain),
    )
    base.update(kw)
    return HistoricalCandidate(**base)


class TestPolicyV11(unittest.TestCase):
    cfg = PolicyConfig()

    def test_config_file_matches_frozen_values(self):
        cfg = load_policy_config()
        self.assertEqual(cfg.version, "amda_policy_v1.3")
        # U14: lambda derived from the thresholds; fallback costs = most expensive measured cost of each action
        self.assertEqual(cfg.cost_lambda, cfg.tau_perf_moderate / (cfg.tau_perf_severe * cfg.cost_retrain))
        self.assertEqual((cfg.cost_lambda, cfg.cost_retrain, cfg.cost_update, cfg.cost_reuse), (0.5, 1.0, 0.76, 0.93))
        self.assertEqual((cfg.tau_perf_moderate, cfg.tau_perf_severe, cfg.min_sample_size), (0.05, 0.10, 50))
        self.assertEqual(cfg.tie_break_order, ("SKIP", "REUSE", "UPDATE", "RETRAIN"))

    def test_measured_costs_per_estimator(self):
        cfg = load_policy_config()
        expected = {
            "RandomForestClassifier": (1.0, 0.76, 0.29), "GradientBoostingClassifier": (1.0, 0.76, 0.18),
            "LogisticRegression": (1.0, 0.76, 0.86), "DecisionTreeClassifier": (1.0, 0.76, 0.93),
            "SGDClassifier": (1.0, 0.76, 0.90), "MultinomialNB": (1.0, 0.76, 0.93),   # unmeasured -> fallback
        }
        for est, (retrain, update, reuse) in expected.items():
            c = cfg.for_estimator(est)
            self.assertEqual((c.cost("RETRAIN"), c.cost("UPDATE"), c.cost("REUSE"), c.cost("SKIP")), (retrain, update, reuse, 0.0), est)
        # The AutoML pipeline stores labels such as "random_forest"; they resolve to the same measured costs
        self.assertEqual(cfg.for_estimator("random_forest").cost("REUSE"), 0.29)

    def test_reuse_versus_retrain_follows_measured_cost(self):
        """Same evidence: a returning regime with a slightly smaller measured reuse gain than the champion's loss.
        Reuse is clearly cheaper for a Random Forest (0.29) and wins; for a Decision Tree it costs about as much as a
        retrain (0.93), so the larger expected benefit of RETRAIN wins."""
        cfg = load_policy_config()
        for est, expected in (("RandomForestClassifier", "REUSE"), ("DecisionTreeClassifier", "RETRAIN")):
            out = decide(_state(champion_degradation=0.985, champion_model_type=est, historical_candidates=(_hist(0.97),)), cfg)
            self.assertEqual(out.selected_action, expected, f"{est}: {out.utility_scores}")

    # Scenario 1: no drift
    def test_no_drift_skips(self):
        out = decide(_state(), self.cfg)
        self.assertEqual((out.selected_action, out.reason_codes), ("SKIP", ["SKIP_STABLE_STREAM"]))

    # Scenario 2 / 7: feature drift without labels never implies degradation
    def test_unlabelled_drift_is_unverified_skip(self):
        out = decide(_state(severity_category="high", drift_score=0.4, labels_available=False,
                            champion_degradation=None, labelled_count=0), self.cfg)
        self.assertEqual(out.selected_action, "SKIP")
        self.assertIn("SKIP_UNSUPERVISED_DRIFT_UNVERIFIED", out.reason_codes)
        self.assertEqual(out.evidence_label, "COVARIATE_SHIFT_UNVERIFIED")
        self.assertNotIn("RETRAIN", out.utility_scores)

    def test_virtual_drift_confirmed_by_labels(self):
        out = decide(_state(severity_category="high", drift_score=0.4, champion_degradation=0.01), self.cfg)
        self.assertEqual(out.reason_codes, ["SKIP_VIRTUAL_DRIFT_CONFIRMED"])

    # Scenario 3: concept drift with labelled performance evidence
    def test_measured_degradation_retrains(self):
        out = decide(_state(champion_degradation=0.12, severity_category="moderate"), self.cfg)
        self.assertEqual(out.selected_action, "RETRAIN")
        self.assertAlmostEqual(out.utility_scores["RETRAIN"], 0.12 / 0.10 - 0.5)
        self.assertEqual(out.evidence_label, "PERFORMANCE_DEGRADATION")

    def test_retrain_threshold_equals_tau_moderate_and_ties_go_to_skip(self):
        tie = decide(_state(champion_degradation=0.05), self.cfg)  # U(RETRAIN) = 0 = U(SKIP)
        self.assertEqual(tie.selected_action, "SKIP")
        self.assertEqual(decide(_state(champion_degradation=0.051), self.cfg).selected_action, "RETRAIN")

    def test_insufficient_labelled_rows_blocks_retrain(self):
        out = decide(_state(champion_degradation=0.2, labelled_count=30), self.cfg)
        self.assertEqual(out.reason_codes, ["SKIP_INSUFFICIENT_RETRAIN_SAMPLES"])
        override = decide(_state(champion_degradation=0.2, labelled_count=30, min_retrain_samples=20), self.cfg)
        self.assertEqual(override.selected_action, "RETRAIN")

    def test_critical_missingness_is_a_hard_gate(self):
        out = decide(_state(max_missingness_delta=0.5, champion_degradation=0.3), self.cfg)
        self.assertEqual((out.selected_action, out.reason_codes), ("SKIP", ["SKIP_CRITICAL_MISSINGNESS"]))

    # Scenario 8: unsupported UPDATE
    def test_update_infeasible_for_non_incremental_estimators(self):
        out = decide(_state(champion_degradation=0.2), self.cfg)
        self.assertNotIn("UPDATE", out.feasible_actions)
        self.assertIn("incremental", out.rejected_reasons["UPDATE"])

    def test_update_chosen_for_incremental_estimator_because_cheaper(self):
        out = decide(_state(champion_degradation=0.2, champion_model_type="SGDClassifier"), self.cfg)
        self.assertEqual(out.selected_action, "UPDATE")

    # Scenario 4: recurring regime A -> B -> A (historical REUSE)
    def test_eligible_historical_model_is_reused_over_retrain(self):
        out = decide(_state(champion_degradation=0.12, historical_candidates=(_hist(0.10),)), self.cfg)
        self.assertEqual(out.selected_action, "REUSE")
        self.assertEqual(out.selected_model_version_id, "hist_v1")

    def test_reuse_requires_regime_match(self):
        out = decide(_state(champion_degradation=0.12, historical_candidates=(_hist(0.10, distance=0.2),)), self.cfg)
        self.assertNotEqual(out.selected_action, "REUSE")
        self.assertIn("regime mismatch", out.rejected_reasons["REUSE"])

    def test_reuse_requires_min_validation_gain_and_compatibility(self):
        small = decide(_state(champion_degradation=0.0, historical_candidates=(_hist(0.005),)), self.cfg)
        self.assertNotIn("REUSE", small.feasible_actions)
        incompatible = decide(_state(historical_candidates=(_hist(0.2, schema_compatible=False),)), self.cfg)
        self.assertNotIn("REUSE", incompatible.feasible_actions)

    def test_reuse_tie_break_prefers_higher_f1_then_most_recent(self):
        older = _hist(0.10, model_version_id="old", created_at="2026-01-01")
        newer = _hist(0.10, model_version_id="new", created_at="2026-06-01")
        out = decide(_state(historical_candidates=(older, newer)), self.cfg)
        self.assertEqual(out.selected_model_version_id, "new")

    # Scenario 6: cost-sensitive decisions
    def test_cost_changes_the_decision(self):
        s = _state(champion_degradation=0.02)
        self.assertEqual(evaluate_variant(s, "A0", self.cfg).selected_action, "SKIP")
        self.assertEqual(evaluate_variant(s, "A2", self.cfg).selected_action, "RETRAIN")

    def test_baselines_and_no_reuse_ablation(self):
        s = _state(champion_degradation=0.12, severity_category="moderate", historical_candidates=(_hist(0.10),))
        self.assertEqual(evaluate_variant(s, "B0", self.cfg).selected_action, "SKIP")
        self.assertEqual(evaluate_variant(s, "B2", self.cfg).selected_action, "RETRAIN")
        self.assertEqual(evaluate_variant(s, "A1", self.cfg).selected_action, "RETRAIN")
        with self.assertRaises(ValueError):
            evaluate_variant(s, "Z9", self.cfg)

    def test_budget_blocks_retrain(self):
        out = decide(_state(champion_degradation=0.3, retrain_budget_available=False), self.cfg)
        self.assertEqual(out.selected_action, "SKIP")

    def test_decisions_are_deterministic(self):
        s = _state(champion_degradation=0.12, historical_candidates=(_hist(0.03), _hist(0.07, model_version_id="h2")))
        self.assertEqual(decide(s, self.cfg).to_dict(), decide(replace(s), self.cfg).to_dict())

    # ---- U3: lower-bound utility (scenario 5: low-confidence drift does not overreact)
    def test_noisy_degradation_skips_with_low_confidence(self):
        out = decide(_state(champion_degradation=0.12, degradation_quantiles=_q(0.12, spread=0.10)), self.cfg)
        self.assertEqual(out.selected_action, "SKIP")
        self.assertEqual(out.reason_codes, ["SKIP_LOW_CONFIDENCE"])
        self.assertLess(out.confidence_by_action["RETRAIN"], 0.95)

    def test_confident_degradation_retrains_and_reports_q(self):
        out = decide(_state(champion_degradation=0.20, degradation_quantiles=_q(0.20, spread=0.05)), self.cfg)
        self.assertEqual(out.selected_action, "RETRAIN")
        self.assertAlmostEqual(out.benefit_lower_bounds["RETRAIN"], 0.15)
        self.assertAlmostEqual(out.utility_scores["RETRAIN"], 0.15 / 0.10 - 0.5)
        self.assertGreaterEqual(out.confidence, 0.95)

    def test_utility_uses_lower_bound_not_point_estimate(self):
        # Point estimate 0.12 alone would RETRAIN; its 95% lower bound 0.04 is below break-even 0.05
        out = decide(_state(champion_degradation=0.12, degradation_quantiles=_q(0.12, spread=0.08)), self.cfg)
        self.assertEqual(out.selected_action, "SKIP")

    def test_missing_resamplable_evidence_fails_closed(self):
        out = decide(_state(champion_degradation=0.30, degradation_quantiles=None), self.cfg)
        self.assertEqual(out.reason_codes, ["SKIP_LOW_CONFIDENCE"])
        self.assertIn("confidence unavailable", out.rejected_reasons["RETRAIN"])

    def test_reuse_requires_resamplable_gain_evidence(self):
        cand = _hist(0.10, gain_quantiles=None)
        out = decide(_state(champion_degradation=0.12, historical_candidates=(cand,)), self.cfg)
        self.assertNotIn("REUSE", out.feasible_actions)
        self.assertIn("confidence unavailable", out.rejected_reasons["REUSE"])

    def test_reuse_vs_retrain_compared_on_lower_bounds(self):
        noisy_reuse = _hist(0.30, gain_quantiles=_q(0.30, spread=0.28))  # LB 0.02
        out = decide(_state(champion_degradation=0.20, degradation_quantiles=_q(0.20, spread=0.02),
                            historical_candidates=(noisy_reuse,)), self.cfg)
        self.assertEqual(out.selected_action, "RETRAIN")  # U(RETRAIN)=1.3 > U(REUSE)=0.15

    def test_confidence_level_comes_from_config(self):
        self.assertEqual(load_policy_config().confidence_level, 0.95)
        self.assertNotIn("confidence_Q_t", decide(_state(), self.cfg).not_modelled)


class TestSeverityCalibration(unittest.TestCase):
    def test_thresholds_are_deterministic_and_ordered(self):
        a = calibrated_severity_thresholds(500, 200)
        b = calibrated_severity_thresholds(500, 200)
        self.assertEqual(a, b)
        self.assertLess(a["theta_1"], a["theta_2"])
        self.assertEqual(a["method"], "null_calibrated_per_batch_size")

    def test_smaller_batches_get_wider_thresholds(self):
        self.assertGreater(calibrated_severity_thresholds(500, 50)["theta_1"],
                           calibrated_severity_thresholds(500, 1000)["theta_1"])

    def test_null_false_alarm_rate_near_five_percent(self):
        t1 = calibrated_severity_thresholds(300, 100)["theta_1"]
        rng = np.random.default_rng(2024)
        alarms = 0
        for _ in range(200):
            s = calculate_feature_drift(rng.normal(0, 1, 300), rng.normal(0, 1, 100), "x")
            alarms += (0.4 * s.ks_statistic + 0.3 * s.wasserstein_distance + 0.3 * s.jensen_shannon_divergence) >= t1
        self.assertLess(alarms / 200, 0.12)

    def test_one_sd_shift_is_flagged(self):
        th = calibrated_severity_thresholds(300, 200)
        rng = np.random.default_rng(7)
        s = calculate_feature_drift(rng.normal(0, 1, 300), rng.normal(1, 1, 200), "x")
        score = 0.4 * s.ks_statistic + 0.3 * s.wasserstein_distance + 0.3 * s.jensen_shannon_divergence
        self.assertGreaterEqual(score, th["theta_2"])


if __name__ == "__main__":
    unittest.main()
