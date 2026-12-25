"""AMDA Unified Decision Policy v1.1 — the single authoritative adaptation policy.

Approved design: AMDA_POLICY_V1_1_DESIGN.md / protocol_v1_1.yaml.

Pure and deterministic: the same DecisionState and PolicyConfig always yield the same
PolicyOutcome. Expected benefit comes only from measured, label-based performance
evidence; drift severity never stands in for benefit. No LLM is involved.

Action semantics:
    SKIP    - no adaptation; keep the champion and record why.
    REUSE   - switch to an eligible, previously validated historical champion.
    UPDATE  - incremental update (only for update-capable estimators).
    RETRAIN - train a candidate; promotion is a separate, gated step.
"""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import yaml

POLICY_VERSION = "amda_policy_v1.3"   # v1.1 rules + U14 measured costs + U16 action-specific benefit
DEFAULT_CONFIG_PATH = Path("configs/policies/amda_policy_v1_1.yaml")
ACTIONS = ("SKIP", "REUSE", "UPDATE", "RETRAIN")
# Model labels used by the AutoML pipeline -> estimator class names (the registry stores class names)
ESTIMATOR_ALIASES = {
    "random_forest": "RandomForestClassifier", "rf": "RandomForestClassifier",
    "gradient_boosting": "GradientBoostingClassifier", "gbm": "GradientBoostingClassifier",
    "logistic_regression": "LogisticRegression", "lr": "LogisticRegression",
    "decision_tree": "DecisionTreeClassifier", "dt": "DecisionTreeClassifier",
    "sgd": "SGDClassifier",
}


def canonical_estimator(name: str) -> str:
    key = str(name or "").strip()
    return ESTIMATOR_ALIASES.get(key.lower().replace("-", "_").replace(" ", "_"), key)


@dataclass(frozen=True)
class PolicyConfig:
    version: str = POLICY_VERSION
    tau_perf_moderate: float = 0.05
    tau_perf_severe: float = 0.10
    confidence_level: float = 0.95   # U3: lower-bound utility at this one-sided confidence
    cost_lambda: float = 0.50
    cost_retrain: float = 1.00
    cost_update: float = 0.30
    cost_reuse: float = 0.10
    cost_skip: float = 0.00
    min_sample_size: int = 50
    min_update_samples: int = 30
    min_validation_gain: float = 0.01
    critical_missingness_delta: float = 0.40
    benefit_prior_strength: float = 3.0   # U16: m0, the weight of the "recovers everything" starting assumption
    benefit_decay: float = 0.98           # U16: gamma, the weight an outcome keeps per later labelled batch
    update_capable_estimators: Tuple[str, ...] = (
        "SGDClassifier", "SGDRegressor", "PassiveAggressiveClassifier", "MultinomialNB",
    )
    tie_break_order: Tuple[str, ...] = ("SKIP", "REUSE", "UPDATE", "RETRAIN")
    # U14: measured relative costs per estimator, ((estimator, ((action, cost), ...)), ...); empty = use the costs above
    costs_by_estimator: Tuple[Tuple[str, Tuple[Tuple[str, float], ...]], ...] = ()

    def cost(self, action: str) -> float:
        return {
            "SKIP": self.cost_skip, "REUSE": self.cost_reuse,
            "UPDATE": self.cost_update, "RETRAIN": self.cost_retrain,
        }[action]

    def for_estimator(self, estimator: str) -> "PolicyConfig":
        """The configuration with the measured costs of this estimator (U14); unchanged if none are configured."""
        table = dict(self.costs_by_estimator)
        estimator = canonical_estimator(estimator)
        if estimator not in table:
            return self
        c = dict(table[estimator])
        return replace_config(
            self,
            cost_retrain=float(c.get("RETRAIN", self.cost_retrain)),
            cost_update=float(c.get("UPDATE", self.cost_update)),
            cost_reuse=float(c.get("REUSE", self.cost_reuse)),
            costs_by_estimator=(),
        )


def load_policy_config(path: Optional[Path] = None) -> PolicyConfig:
    """Reads configs/policies/amda_policy_v1_1.yaml, including the measured costs per estimator (U14).
    Without the file, the built-in PolicyConfig() defaults apply: the protocol v1.0 assumed costs (1.0 / 0.3 / 0.1),
    which the unit tests use to exercise the decision rules with fixed numbers."""
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not cfg_path.is_file():
        return PolicyConfig()
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    perf, costs, cons = raw.get("performance", {}), raw.get("costs", {}), raw.get("constraints", {})
    return PolicyConfig(
        version=str(raw.get("policy", {}).get("version", POLICY_VERSION)),
        tau_perf_moderate=float(perf.get("tau_perf_moderate", 0.05)),
        tau_perf_severe=float(perf.get("tau_perf_severe", 0.10)),
        confidence_level=float((raw.get("confidence") or {}).get("level", 0.95)),
        benefit_prior_strength=float((raw.get("action_benefit") or {}).get("prior_strength", 3.0)),
        benefit_decay=float((raw.get("action_benefit") or {}).get("decay", 0.98)),
        cost_lambda=float(costs.get("lambda", 0.50)),
        cost_retrain=float(costs.get("retrain", 1.00)),
        cost_update=float(costs.get("update", 0.30)),
        cost_reuse=float(costs.get("reuse", 0.10)),
        cost_skip=float(costs.get("skip", 0.00)),
        min_sample_size=int(cons.get("min_sample_size", 50)),
        min_update_samples=int(cons.get("min_update_samples", 30)),
        min_validation_gain=float(cons.get("min_validation_gain", 0.01)),
        critical_missingness_delta=float(cons.get("critical_missingness_delta", 0.40)),
        update_capable_estimators=tuple(cons.get("update_capable_estimators", PolicyConfig.update_capable_estimators)),
        tie_break_order=tuple(cons.get("tie_break_order", PolicyConfig.tie_break_order)),
        costs_by_estimator=tuple(
            (str(est), tuple((str(a).upper(), float(v)) for a, v in (vals or {}).items()))
            for est, vals in (costs.get("measured_by_estimator") or {}).items()
        ),
    )


@dataclass(frozen=True)
class HistoricalCandidate:
    """A former champion considered for REUSE, with its measured evidence."""
    model_version_id: str
    regime_distance: Optional[float]      # D(X_t, X_ref,k)
    regime_threshold: Optional[float]     # calibrated theta_1 at these sample sizes
    schema_compatible: bool
    artifacts_loadable: bool
    measured_macro_f1: Optional[float]    # on the labelled batch rows
    absolute_gain: Optional[float]        # F1_k - F1_champ
    created_at: str = ""
    gain_quantiles: Optional[Tuple[float, ...]] = None  # paired bootstrap of absolute gain, 0..100th percentile

    def ineligibility(self, cfg: PolicyConfig) -> Optional[str]:
        if not self.artifacts_loadable:
            return "artifacts not loadable"
        if not self.schema_compatible:
            return "feature schema or class encoding incompatible"
        if self.regime_distance is None or self.regime_threshold is None:
            return "regime distance unavailable"
        if self.regime_distance >= self.regime_threshold:
            return f"regime mismatch (D={self.regime_distance:.4f} >= theta_1={self.regime_threshold:.4f})"
        if self.absolute_gain is None:
            return "no measured performance on labelled batch"
        if self.absolute_gain < cfg.min_validation_gain:
            return f"measured gain {self.absolute_gain:+.4f} < min_validation_gain {cfg.min_validation_gain:.2f}"
        if not self.gain_quantiles:
            return "no resamplable evidence for the gain (confidence unavailable)"
        return None


@dataclass(frozen=True)
class DecisionState:
    """z_t. Components the system cannot measure are explicit, never fabricated."""
    drift_score: float
    severity_category: str                       # low / moderate / high (calibrated)
    sample_count: int
    max_missingness_delta: float
    labels_available: bool
    labelled_count: int = 0
    labelled_class_count: int = 0
    champion_degradation: Optional[float] = None  # ABSOLUTE macro-F1 degradation vs baseline (U5)
    champion_model_type: str = "unknown"
    historical_candidates: Tuple[HistoricalCandidate, ...] = ()
    min_retrain_samples: Optional[int] = None    # request override of cfg.min_sample_size
    retrain_budget_available: bool = True
    # Bootstrap quantiles (0..100th percentile) of champion_degradation; None = confidence unavailable (U3)
    degradation_quantiles: Optional[Tuple[float, ...]] = None
    # U16: ((action, rho), ...), the share of the predicted benefit that past executions of the action realised
    # (policy/action_benefit.py); None or a missing action = 1, i.e. the U3 rule
    recovery_fractions: Optional[Tuple[Tuple[str, float], ...]] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["historical_candidates"] = [asdict(h) for h in self.historical_candidates]
        return d


@dataclass
class PolicyOutcome:
    selected_action: str
    reason_codes: List[str]
    decision_reason: str
    feasible_actions: List[str]
    rejected_reasons: Dict[str, str]
    utility_scores: Dict[str, float]
    evidence_label: str                          # R_t (rule-based evidence classification)
    selected_model_version_id: Optional[str] = None
    policy_version: str = POLICY_VERSION
    confidence: Optional[float] = None                  # Q_t of the selected adaptation (None for SKIP / unavailable)
    confidence_by_action: Dict[str, float] = field(default_factory=dict)  # P(benefit > break-even)
    benefit_lower_bounds: Dict[str, float] = field(default_factory=dict)  # one-sided lower bounds used in U(a)
    not_modelled: List[str] = field(default_factory=lambda: ["operational_risk_R_op", "staleness"])

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_GRID = tuple(float(i) for i in range(101))


def lower_bound(quantiles: Tuple[float, ...], level: float) -> float:
    """One-sided lower confidence bound: the (1 - level) quantile of the bootstrap distribution."""
    return float(np.interp((1.0 - level) * 100.0, _GRID, quantiles))


def prob_exceeds(quantiles: Tuple[float, ...], threshold: float) -> float:
    """Q: bootstrap probability that the benefit exceeds threshold (interpolated from the quantile grid)."""
    q = np.asarray(quantiles, dtype=float)
    if threshold < q[0]:
        return 1.0
    if threshold >= q[-1]:
        return 0.0
    return float(1.0 - np.interp(threshold, q, _GRID) / 100.0)


def break_even(action: str, cfg: PolicyConfig) -> float:
    """Benefit at which U(action) equals U(SKIP): Delta / tau_severe = lambda * (c_a - c_skip)."""
    return cfg.cost_lambda * (cfg.cost(action) - cfg.cost_skip) * cfg.tau_perf_severe


def prob_exceeds_break_even(quantiles: Tuple[float, ...], action: str, rho: float, cfg: PolicyConfig) -> float:
    """Q for the action-specific benefit rho * Delta (U16); an action that recovers nothing cannot break even."""
    return prob_exceeds(quantiles, break_even(action, cfg) / rho) if rho > 0 else 0.0


def classify_evidence(state: DecisionState, cfg: PolicyConfig) -> str:
    """R_t: deterministic, rule-based description of the observed evidence (not a learned RCA)."""
    if state.max_missingness_delta >= cfg.critical_missingness_delta:
        return "DATA_QUALITY"
    shifted = state.severity_category in ("moderate", "high")
    if state.labels_available and state.champion_degradation is not None:
        if state.champion_degradation >= cfg.tau_perf_moderate:
            return "PERFORMANCE_DEGRADATION"
        return "COVARIATE_SHIFT_PERFORMANCE_STABLE" if shifted else "STABLE"
    return "COVARIATE_SHIFT_UNVERIFIED" if shifted else "STABLE"


def decide(state: DecisionState, cfg: Optional[PolicyConfig] = None) -> PolicyOutcome:
    """Selects exactly one action: safety gates -> feasibility -> utility -> deterministic tie-break."""
    cfg = (cfg or PolicyConfig()).for_estimator(state.champion_model_type)
    label = classify_evidence(state, cfg)
    rejected: Dict[str, str] = {}
    min_retrain = int(state.min_retrain_samples) if state.min_retrain_samples is not None else cfg.min_sample_size

    # Safety gate: corrupted stream
    if state.max_missingness_delta >= cfg.critical_missingness_delta:
        reason = (
            f"Severe missingness surge (max delta={state.max_missingness_delta:.1%} >= "
            f"{cfg.critical_missingness_delta:.0%}); adapting on corrupted data is unsafe."
        )
        return PolicyOutcome("SKIP", ["SKIP_CRITICAL_MISSINGNESS"], reason, ["SKIP"],
                             {a: "Blocked by data-quality safety gate." for a in ACTIONS if a != "SKIP"},
                             {"SKIP": 0.0}, label, policy_version=cfg.version)

    # Without labels there is no measured benefit: never infer degradation from drift
    if not state.labels_available or state.champion_degradation is None:
        for a in ("REUSE", "UPDATE", "RETRAIN"):
            rejected[a] = "Requires labelled evidence to measure benefit (missing_label_behavior: mark_unavailable)."
        if state.severity_category in ("moderate", "high"):
            code, reason = "SKIP_UNSUPERVISED_DRIFT_UNVERIFIED", (
                f"Distribution shift observed (D={state.drift_score:.4f}, {state.severity_category}) but no labels: "
                "performance impact is unverified, so no adaptation benefit can be measured. Champion kept; continue monitoring."
            )
        else:
            code, reason = "SKIP_STABLE_STREAM", "No significant distribution shift and no labels. Champion kept."
        return PolicyOutcome("SKIP", [code], reason, ["SKIP"], rejected, {"SKIP": 0.0}, label, policy_version=cfg.version)

    deg = float(state.champion_degradation)

    # Feasibility
    feasible: List[str] = ["SKIP"]
    if not state.retrain_budget_available:
        rejected["RETRAIN"] = "Resource budget does not permit retraining."
    elif state.labelled_count < min_retrain:
        rejected["RETRAIN"] = f"Labelled rows ({state.labelled_count}) below minimum ({min_retrain})."
    elif state.labelled_class_count < 2:
        rejected["RETRAIN"] = "Labelled batch has fewer than 2 classes."
    else:
        feasible.append("RETRAIN")

    if state.champion_model_type not in cfg.update_capable_estimators:
        rejected["UPDATE"] = f"Estimator '{state.champion_model_type}' does not support incremental learning (partial_fit)."
    elif state.labelled_count < cfg.min_update_samples:
        rejected["UPDATE"] = f"Labelled rows ({state.labelled_count}) below update minimum ({cfg.min_update_samples})."
    else:
        feasible.append("UPDATE")

    eligible_reuse: List[HistoricalCandidate] = []
    reuse_notes: List[str] = []
    for cand in state.historical_candidates:
        why = cand.ineligibility(cfg)
        if why is None:
            eligible_reuse.append(cand)
        else:
            reuse_notes.append(f"{cand.model_version_id}: {why}")
    if eligible_reuse:
        feasible.append("REUSE")
    else:
        rejected["REUSE"] = (
            "No eligible historical model. " + ("; ".join(reuse_notes) if reuse_notes else "No former champions with recorded references.")
        )

    # Confidence (U3): benefit enters the utility as its one-sided lower confidence bound
    level = cfg.confidence_level
    deg_q = tuple(state.degradation_quantiles) if state.degradation_quantiles else None
    for a in ("RETRAIN", "UPDATE"):
        if a in feasible and deg_q is None:
            feasible.remove(a)
            rejected[a] = "No resamplable performance evidence: confidence unavailable, so no adaptation (fail closed)."

    # Utilities: U(a) = LB_level(Delta_a) / tau_severe - lambda * c_a   (measured benefit only)
    # U16: the benefit of each action is scaled by its observed recovery fraction rho_a (1 when none is supplied)
    lam, tau = cfg.cost_lambda, cfg.tau_perf_severe
    rho = {a: 1.0 for a in ACTIONS}
    rho.update({a: min(1.0, max(0.0, float(v))) for a, v in (state.recovery_fractions or ())})
    utilities: Dict[str, float] = {"SKIP": round(-lam * cfg.cost_skip, 6)}
    lower: Dict[str, float] = {}
    conf: Dict[str, float] = {}
    best_reuse: Optional[HistoricalCandidate] = None
    if deg_q is not None:
        deg_lb = lower_bound(deg_q, level)
        for a in ("RETRAIN", "UPDATE"):
            if a in feasible:
                lower[a] = round(rho[a] * deg_lb, 6)
                conf[a] = round(prob_exceeds_break_even(deg_q, a, rho[a], cfg), 4)
                utilities[a] = round(rho[a] * deg_lb / tau - lam * cfg.cost(a), 6)
    if eligible_reuse:
        # Highest lower-bound gain wins; ties -> most recently created version (stable two-pass sort)
        by_recency = sorted(eligible_reuse, key=lambda c: c.created_at, reverse=True)
        best_reuse = sorted(by_recency, key=lambda c: -lower_bound(c.gain_quantiles, level))[0]
        gain_lb = rho["REUSE"] * lower_bound(best_reuse.gain_quantiles, level)
        lower["REUSE"] = round(gain_lb, 6)
        conf["REUSE"] = round(prob_exceeds_break_even(best_reuse.gain_quantiles, "REUSE", rho["REUSE"], cfg), 4)
        utilities["REUSE"] = round(gain_lb / tau - lam * cfg.cost_reuse, 6)

    # Deterministic selection: highest utility, ties broken by the configured order (SKIP first)
    order = {a: i for i, a in enumerate(cfg.tie_break_order)}
    best = sorted(utilities.items(), key=lambda kv: (-kv[1], order.get(kv[0], 99)))[0][0]
    if best != "SKIP" and not utilities[best] > utilities["SKIP"]:
        best = "SKIP"

    common = dict(confidence_by_action=conf, benefit_lower_bounds=lower, policy_version=cfg.version)
    if best == "RETRAIN":
        return PolicyOutcome(
            "RETRAIN", ["RETRAIN_MEASURED_DEGRADATION"],
            f"Measured macro-F1 degradation {deg:.4f} (one-sided {level:.0%} lower bound {lower['RETRAIN']:.4f}; "
            f"Q={conf['RETRAIN']:.1%} that it exceeds break-even {break_even('RETRAIN', cfg):.3f}) gives "
            f"U(RETRAIN)={utilities['RETRAIN']:+.4f} > U(SKIP)={utilities['SKIP']:+.4f}. Full retraining recommended: "
            "a candidate is trained on the labelled batch (window) and must pass the candidate gate before any promotion.",
            feasible, rejected, utilities, label, confidence=conf["RETRAIN"], **common,
        )
    if best == "UPDATE":
        return PolicyOutcome(
            "UPDATE", ["UPDATE_INCREMENTAL"],
            f"Incremental update of {state.champion_model_type} has the highest utility ({utilities['UPDATE']:+.4f}; "
            f"Q={conf['UPDATE']:.1%}).",
            feasible, rejected, utilities, label, confidence=conf["UPDATE"], **common,
        )
    if best == "REUSE" and best_reuse is not None:
        return PolicyOutcome(
            "REUSE", ["REUSE_HISTORICAL_MODEL"],
            f"Historical champion {best_reuse.model_version_id} matches the current regime "
            f"(D={best_reuse.regime_distance:.4f} < {best_reuse.regime_threshold:.4f}) and measured macro-F1 "
            f"{best_reuse.measured_macro_f1:.4f} beats the champion by {best_reuse.absolute_gain:+.4f} "
            f"(gain lower bound {lower['REUSE']:+.4f}, Q={conf['REUSE']:.1%}); "
            f"U(REUSE)={utilities['REUSE']:+.4f}. Switching still requires the candidate gate.",
            feasible, rejected, utilities, label, selected_model_version_id=best_reuse.model_version_id,
            confidence=conf["REUSE"], **common,
        )

    # SKIP with the most specific reason
    if deg >= cfg.tau_perf_moderate:
        retrain_reason = rejected.get("RETRAIN", "")
        if "RETRAIN" not in feasible and "confidence unavailable" not in retrain_reason:
            code = "SKIP_INSUFFICIENT_RETRAIN_SAMPLES"
            reason = f"Measured degradation {deg:.4f} but RETRAIN infeasible: {retrain_reason}"
        else:
            code = "SKIP_LOW_CONFIDENCE"
            q = conf.get("RETRAIN")
            reason = (
                f"Measured degradation {deg:.4f} exceeds tau_moderate {cfg.tau_perf_moderate:.2f}, but the evidence is "
                + (f"not strong enough: Q={q:.1%} that it exceeds break-even {break_even('RETRAIN', cfg):.3f} "
                   f"(required {level:.0%}; lower bound {lower.get('RETRAIN', float('nan')):.4f})."
                   if q is not None else "not resamplable (confidence unavailable).")
                + " Champion kept; continue monitoring."
            )
    elif state.severity_category in ("moderate", "high"):
        code = "SKIP_VIRTUAL_DRIFT_CONFIRMED"
        reason = (
            f"Distribution shift (D={state.drift_score:.4f}, {state.severity_category}) but labels confirm "
            f"sub-threshold degradation (macro-F1 degradation={deg:.4f} < {cfg.tau_perf_moderate:.4f}). "
            "Champion kept (virtual drift confirmed)."
        )
    else:
        code = "SKIP_STABLE_STREAM"
        reason = f"Distribution and measured performance stable (degradation {deg:.4f}). Champion kept."
    return PolicyOutcome("SKIP", [code], reason, feasible, rejected, utilities, label, **common)


# ----------------------------------------------------------------------------
# Ablations and baselines (protocol_v1.yaml: policy_variants), on the same evidence
# ----------------------------------------------------------------------------
SUPPORTED_VARIANTS = ("A0", "A1", "A2", "B0", "B2")


def evaluate_variant(state: DecisionState, variant: str = "A0", cfg: Optional[PolicyConfig] = None) -> PolicyOutcome:
    """A0 = full policy; A1 = no REUSE; A2 = no cost (lambda = 0);
    B0 = never adapt; B2 = retrain whenever calibrated severity is MODERATE or HIGH."""
    cfg = cfg or PolicyConfig()
    variant = (variant or "A0").upper()
    if variant == "A0":
        return decide(state, cfg)
    if variant == "A1":
        return decide(replace_state(state, historical_candidates=()), cfg)
    if variant == "A2":
        return decide(state, replace_config(cfg, cost_lambda=0.0))
    label = classify_evidence(state, cfg)
    if variant == "B0":
        return PolicyOutcome("SKIP", ["B0_NO_ADAPTATION"], "Baseline B0: static champion; adaptation prohibited.",
                             ["SKIP"], {a: "Prohibited by B0" for a in ACTIONS if a != "SKIP"}, {"SKIP": 0.0},
                             label, policy_version=f"{cfg.version}:B0")
    if variant == "B2":
        alarm = state.severity_category in ("moderate", "high")
        action = "RETRAIN" if alarm else "SKIP"
        return PolicyOutcome(action, ["B2_DRIFT_ALARM" if alarm else "B2_NO_ALARM"],
                             f"Baseline B2: drift alarm {'fired' if alarm else 'not fired'} (severity {state.severity_category}).",
                             ["SKIP", "RETRAIN"], {}, {}, label, policy_version=f"{cfg.version}:B2")
    raise ValueError(f"Unsupported policy variant '{variant}'. Supported: {SUPPORTED_VARIANTS}")


def replace_state(state: DecisionState, **changes: Any) -> DecisionState:
    from dataclasses import replace
    return replace(state, **changes)


def replace_config(cfg: PolicyConfig, **changes: Any) -> PolicyConfig:
    from dataclasses import replace
    return replace(cfg, **changes)
