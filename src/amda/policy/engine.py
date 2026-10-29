"""LEGACY research engine (Algorithm 1, protocol v1.0). Not authoritative.

Superseded on 2026-10-28 by src/amda/policy/amda_policy.py (policy v1.1), which is the only engine
used by the operational loop, /policy/evaluate and the LangGraph workflow. Kept unchanged so
historical v1.0 behaviour stays reproducible; its drift-score benefit proxy is not used for decisions.
"""

from __future__ import annotations
from typing import Dict, Any, List, Optional
from .actions import AdaptationAction
from .models import EvidenceObject, PolicyDecision
from .conditions import get_feasible_actions
from .utility import calculate_action_utilities


class AMDAEngine:
    """Authoritative deterministic adaptation decision engine.

    Determines the single binding adaptation action among RETRAIN, UPDATE, REUSE, SKIP.
    Strictly independent of LLM inference or network dependencies.
    """

    def __init__(
        self,
        theta_1: float = 0.05,
        theta_2: float = 0.10,
        tau_perf_moderate: float = 0.05,
        tau_perf_severe: float = 0.10,
        lambda_cost: float = 0.50,
        c_retrain: float = 1.00,
        c_update: float = 0.30,
        c_reuse: float = 0.10,
        c_skip: float = 0.00,
        c_stale: float = 0.20,
    ):
        self.theta_1 = theta_1
        self.theta_2 = theta_2
        self.tau_perf_moderate = tau_perf_moderate
        self.tau_perf_severe = tau_perf_severe
        self.lambda_cost = lambda_cost
        self.c_retrain = c_retrain
        self.c_update = c_update
        self.c_reuse = c_reuse
        self.c_skip = c_skip
        self.c_stale = c_stale

    def evaluate(
        self,
        evidence: EvidenceObject,
        policy_variant: str = "A0",
    ) -> PolicyDecision:
        """Evaluates structured evidence E_t and produces the authoritative PolicyDecision."""
        feasible_actions, rejected_reasons = get_feasible_actions(evidence)

        # Baseline variants handling
        if policy_variant == "B0":
            # NO_ADAPTATION: always SKIP
            return PolicyDecision(
                selected_action=AdaptationAction.SKIP,
                policy_variant=policy_variant,
                decision_reason="Baseline B0: Static incumbent deployment; adaptation is prohibited",
                utility_scores={"SKIP": 0.0},
                feasible_actions=["SKIP"],
                rejected_reasons={"RETRAIN": "Prohibited by B0", "UPDATE": "Prohibited by B0", "REUSE": "Prohibited by B0"},
                evidence_snapshot=evidence.to_dict(),
            )

        if policy_variant == "B2":
            # DRIFT_TRIGGERED_RETRAINING: retrain if drift severity exceeds threshold
            if evidence.drift_severity >= self.theta_1 and str(AdaptationAction.RETRAIN) in feasible_actions:
                return PolicyDecision(
                    selected_action=AdaptationAction.RETRAIN,
                    policy_variant=policy_variant,
                    decision_reason=f"Baseline B2: Drift alarm fired (severity S={evidence.drift_severity:.4f} >= {self.theta_1})",
                    utility_scores={"RETRAIN": 1.0, "SKIP": 0.0},
                    feasible_actions=feasible_actions,
                    rejected_reasons=rejected_reasons,
                    evidence_snapshot=evidence.to_dict(),
                )
            return PolicyDecision(
                selected_action=AdaptationAction.SKIP,
                policy_variant=policy_variant,
                decision_reason=f"Baseline B2: No drift alarm (severity S={evidence.drift_severity:.4f} < {self.theta_1})",
                utility_scores={"RETRAIN": 0.0, "SKIP": 1.0},
                feasible_actions=feasible_actions,
                rejected_reasons=rejected_reasons,
                evidence_snapshot=evidence.to_dict(),
            )

        # Calculate utilities
        lambda_val = 0.0 if policy_variant == "A2" else self.lambda_cost
        utilities = calculate_action_utilities(
            evidence,
            theta_1=self.theta_1,
            theta_2=self.theta_2,
            tau_perf=self.tau_perf_severe,
            c_retrain=self.c_retrain,
            c_update=self.c_update,
            c_reuse=self.c_reuse,
            c_skip=self.c_skip,
            c_stale=self.c_stale,
            lambda_cost=lambda_val,
        )

        # -------------------------------------------------------------
        # ALGORITHM 1: Authoritative Priority Evaluation Order
        # -------------------------------------------------------------

        # Gate 1: Data Quality and Sample Sufficiency
        if not evidence.data_quality_valid or evidence.sample_count < evidence.min_sample_threshold:
            return PolicyDecision(
                selected_action=AdaptationAction.SKIP,
                policy_variant=policy_variant,
                decision_reason=f"Data quality invalid or sample count ({evidence.sample_count}) insufficient for safe decision",
                utility_scores=utilities,
                feasible_actions=["SKIP"],
                rejected_reasons=rejected_reasons,
                evidence_snapshot=evidence.to_dict(),
            )

        # Gate 2: Distribution Stability and Performance Invariance
        if (
            evidence.labels_available
            and evidence.performance_degradation < self.tau_perf_moderate
            and evidence.drift_severity < self.theta_1
        ):
            return PolicyDecision(
                selected_action=AdaptationAction.SKIP,
                policy_variant=policy_variant,
                decision_reason=f"Performance stable (degradation {evidence.performance_degradation:.4f} < {self.tau_perf_moderate}) and drift negligible (S={evidence.drift_severity:.4f} < {self.theta_1})",
                utility_scores=utilities,
                feasible_actions=feasible_actions,
                rejected_reasons=rejected_reasons,
                evidence_snapshot=evidence.to_dict(),
            )

        # Gate 3: Concept Recurrence and Historical Model Reuse
        # Ignored in ablation A1 (No Reuse)
        if policy_variant != "A1" and evidence.has_compatible_historical_concept:
            if str(AdaptationAction.REUSE) in feasible_actions and utilities[str(AdaptationAction.REUSE)] > utilities[str(AdaptationAction.SKIP)]:
                return PolicyDecision(
                    selected_action=AdaptationAction.REUSE,
                    policy_variant=policy_variant,
                    decision_reason=f"Compatible historical concept matched (Similarity={evidence.historical_concept_similarity:.4f} >= 0.85); REUSE maximizes expected utility",
                    utility_scores=utilities,
                    feasible_actions=feasible_actions,
                    rejected_reasons=rejected_reasons,
                    evidence_snapshot=evidence.to_dict(),
                )

        # Gate 4: Incremental Model Updating
        # Requires update-capable estimator (e.g. SGD) and moderate severity
        is_moderate = self.theta_1 <= evidence.drift_severity < self.theta_2
        is_moderate_deg = self.tau_perf_moderate <= evidence.performance_degradation < self.tau_perf_severe if evidence.labels_available else False

        if (is_moderate or is_moderate_deg) and str(AdaptationAction.UPDATE) in feasible_actions:
            if utilities[str(AdaptationAction.UPDATE)] > utilities[str(AdaptationAction.SKIP)]:
                return PolicyDecision(
                    selected_action=AdaptationAction.UPDATE,
                    policy_variant=policy_variant,
                    decision_reason=f"Incremental learning supported on {evidence.model_type} and justified by moderate drift (S={evidence.drift_severity:.4f})",
                    utility_scores=utilities,
                    feasible_actions=feasible_actions,
                    rejected_reasons=rejected_reasons,
                    evidence_snapshot=evidence.to_dict(),
                )

        # Gate 5: Full Retraining
        # Triggered by high drift severity or severe performance degradation
        is_high_drift = evidence.drift_severity >= self.theta_2
        is_severe_deg = evidence.performance_degradation >= self.tau_perf_severe if evidence.labels_available else False

        if (is_high_drift or is_severe_deg) and str(AdaptationAction.RETRAIN) in feasible_actions:
            if utilities[str(AdaptationAction.RETRAIN)] > utilities[str(AdaptationAction.SKIP)]:
                reason_cause = "high drift severity" if is_high_drift else "severe performance degradation"
                return PolicyDecision(
                    selected_action=AdaptationAction.RETRAIN,
                    policy_variant=policy_variant,
                    decision_reason=f"Full retraining justified by {reason_cause} (S={evidence.drift_severity:.4f}, degradation={evidence.performance_degradation:.4f})",
                    utility_scores=utilities,
                    feasible_actions=feasible_actions,
                    rejected_reasons=rejected_reasons,
                    evidence_snapshot=evidence.to_dict(),
                )

        # Gate 6: Default SKIP Fallback
        return PolicyDecision(
            selected_action=AdaptationAction.SKIP,
            policy_variant=policy_variant,
            decision_reason="No adaptation action met execution thresholds or expected utility exceeded cost; incumbent retained",
            utility_scores=utilities,
            feasible_actions=feasible_actions,
            rejected_reasons=rejected_reasons,
            evidence_snapshot=evidence.to_dict(),
        )
