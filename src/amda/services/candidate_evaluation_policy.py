"""AMDA Stage 4.3.3: Versioned Multi-Metric Candidate Evaluation Policy.

Replaces provisional scalar heuristic with an immutable, versioned, multi-metric evaluation
contract comparing candidate and incumbent models fairly on identical holdout observations.

Evaluation Dimensions:
1. Primary Metric: Macro-F1 arithmetic gain Delta_F1 = F1_cand - F1_incumb >= margin_threshold
2. Paired Uncertainty: Paired stratified/empirical bootstrap confidence interval CI_lower > 0.0
3. Accuracy Guardrail: Delta_Acc = Acc_cand - Acc_incumb >= -accuracy_epsilon
4. Per-Class Recall Floor: Delta_R_k = R_cand,k - R_incumb,k >= -recall_epsilon for all classes k
5. Macro-Precision Guardrail: Delta_P = P_cand - P_incumb >= -precision_epsilon
6. Data Adequacy: N >= min_holdout_samples and min_k(n_k) >= min_class_support
"""

from __future__ import annotations
import json
import hashlib
from dataclasses import dataclass, field, asdict, replace
from typing import Dict, Any, List, Optional, Tuple, Set, Sequence
import numpy as np


# ==============================================================================
# Decision Outcomes & Precedence
# ==============================================================================

class EvaluationOutcome:
    PASSED = "PASSED"
    REJECTED_INSUFFICIENT_GAIN = "REJECTED_INSUFFICIENT_GAIN"
    REJECTED_UNCERTAINTY = "REJECTED_UNCERTAINTY"
    REJECTED_GUARDRAIL_REGRESSION = "REJECTED_GUARDRAIL_REGRESSION"
    INCONCLUSIVE_INSUFFICIENT_DATA = "INCONCLUSIVE_INSUFFICIENT_DATA"
    INCONCLUSIVE_EVALUATION_ERROR = "INCONCLUSIVE_EVALUATION_ERROR"


# ==============================================================================
# Policy Configuration Contract
# ==============================================================================

@dataclass(frozen=True)
class MultiMetricPolicyConfig:
    policy_version: str = "multi_metric_v1"
    margin_threshold: float = 0.0100
    accuracy_epsilon: float = 0.0100
    recall_epsilon: float = 0.0300
    precision_epsilon: float = 0.0300
    bootstrap_b: int = 1000
    confidence_level: float = 0.95
    seed: int = 42
    min_holdout_samples: int = 20  # Provisional default; calibrated per dataset
    min_class_support: int = 5      # Provisional minimum true instances per class

    def content_hash(self) -> str:
        """Returns deterministic SHA-256 hash of canonical configuration parameters."""
        canonical = json.dumps(asdict(self), sort_keys=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


# U17 (protocol_v1_1.yaml): macro_f1_v2 keeps the gain, uncertainty and data-adequacy rules of multi_metric_v1 and drops
# its accuracy / precision / recall guardrails: a tolerance of 1.0 can never be exceeded, and the changes stay reported.
EVALUATION_POLICIES: Dict[str, MultiMetricPolicyConfig] = {
    "multi_metric_v1": MultiMetricPolicyConfig(),
    "macro_f1_v2": MultiMetricPolicyConfig(
        policy_version="macro_f1_v2", accuracy_epsilon=1.0, recall_epsilon=1.0, precision_epsilon=1.0),
}
ACTIVE_EVALUATION_POLICY = "macro_f1_v2"


def active_policy_config(overrides: Optional[Dict[str, Any]] = None) -> MultiMetricPolicyConfig:
    """The gate new candidates are evaluated with, plus a project's optional overrides (an override changes the
    content hash, so promotion fails closed)."""
    base = EVALUATION_POLICIES[ACTIVE_EVALUATION_POLICY]
    changes = {k: type(v)(overrides[k]) for k, v in asdict(base).items()
               if k != "policy_version" and k in (overrides or {})}
    return replace(base, **changes)


@dataclass
class MultiMetricEvaluationResult:
    passed: bool
    terminal_outcome: str
    primary_metric_gain: float
    margin_threshold: float
    ci_lower: float
    ci_upper: float
    rejection_reasons: List[str]
    candidate_metrics: Dict[str, Any]
    baseline_metrics: Dict[str, Any]
    guardrail_checks: Dict[str, Any]
    policy_version: str
    policy_content_hash: str
    holdout_summary: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.passed,
            "terminal_outcome": self.terminal_outcome,
            "primary_metric_gain": round(self.primary_metric_gain, 4),
            "margin_threshold": self.margin_threshold,
            "ci_lower": round(self.ci_lower, 4),
            "ci_upper": round(self.ci_upper, 4),
            "rejection_reasons": self.rejection_reasons,
            "candidate_metrics": self.candidate_metrics,
            "baseline_metrics": self.baseline_metrics,
            "guardrail_checks": self.guardrail_checks,
            "policy_version": self.policy_version,
            "policy_content_hash": self.policy_content_hash,
            "holdout_summary": self.holdout_summary,
        }


# ==============================================================================
# Core Pure-Numpy Evaluation Logic
# ==============================================================================

def compute_per_class_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    classes: np.ndarray,
) -> Dict[int, Dict[str, float]]:
    """Calculates TP, FP, FN, precision, recall, and F1 per class with zero-division convention."""
    res = {}
    for k in classes:
        k_int = int(k)
        tp = int(np.sum((y_true == k) & (y_pred == k)))
        fp = int(np.sum((y_true != k) & (y_pred == k)))
        fn = int(np.sum((y_true == k) & (y_pred != k)))
        support = int(np.sum(y_true == k))

        prec = float(tp / (tp + fp)) if (tp + fp) > 0 else 0.0
        rec = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
        denom_f1 = 2 * tp + fp + fn
        f1 = float(2.0 * tp / denom_f1) if denom_f1 > 0 else 0.0

        res[k_int] = {
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "support": support,
            "tp": tp,
            "fp": fp,
            "fn": fn,
        }
    return res


def compute_paired_bootstrap_ci(
    y_true: np.ndarray,
    y_cand: np.ndarray,
    y_incumb: np.ndarray,
    classes: np.ndarray,
    b_replicates: int = 1000,
    confidence_level: float = 0.95,
    seed: int = 42,
) -> Tuple[float, float, np.ndarray]:
    """Computes paired empirical bootstrap distribution and confidence interval for Delta Macro-F1.
    
    Both models are evaluated on identical resampled holdout observation indices.
    Vectorized across all replicates for deterministic, high-performance execution.
    """
    n_samples = len(y_true)
    rng = np.random.default_rng(seed)
    
    # Sample (B, N) paired indices with replacement
    indices = rng.integers(0, n_samples, size=(b_replicates, n_samples))
    
    y_true_boot = y_true[indices]
    y_cand_boot = y_cand[indices]
    y_incumb_boot = y_incumb[indices]
    
    k_classes = len(classes)
    diffs = np.zeros(b_replicates, dtype=np.float64)
    
    for k in classes:
        # Candidate replicate F1
        tp_c = np.sum((y_true_boot == k) & (y_cand_boot == k), axis=1)
        fp_c = np.sum((y_true_boot != k) & (y_cand_boot == k), axis=1)
        fn_c = np.sum((y_true_boot == k) & (y_cand_boot != k), axis=1)
        denom_c = 2 * tp_c + fp_c + fn_c
        f1_c_k = np.divide(2.0 * tp_c, denom_c, out=np.zeros(b_replicates, dtype=np.float64), where=(denom_c > 0))
        
        # Incumbent replicate F1
        tp_i = np.sum((y_true_boot == k) & (y_incumb_boot == k), axis=1)
        fp_i = np.sum((y_true_boot != k) & (y_incumb_boot == k), axis=1)
        fn_i = np.sum((y_true_boot == k) & (y_incumb_boot != k), axis=1)
        denom_i = 2 * tp_i + fp_i + fn_i
        f1_i_k = np.divide(2.0 * tp_i, denom_i, out=np.zeros(b_replicates, dtype=np.float64), where=(denom_i > 0))
        
        diffs += (f1_c_k - f1_i_k) / k_classes
        
    alpha = 1.0 - confidence_level
    lower_pct = 100.0 * (alpha / 2.0)
    upper_pct = 100.0 * (1.0 - (alpha / 2.0))
    
    ci_lower = float(np.percentile(diffs, lower_pct))
    ci_upper = float(np.percentile(diffs, upper_pct))
    
    return ci_lower, ci_upper, diffs


# ==============================================================================
# Multi-Metric Evaluation Policy Engine
# ==============================================================================

class MultiMetricEvaluationPolicy:
    """Evaluates candidate vs incumbent models against versioned multi-metric guardrails."""

    def __init__(self, config: Optional[MultiMetricPolicyConfig] = None):
        self.config = config or MultiMetricPolicyConfig()

    def evaluate(
        self,
        y_true: Any,
        y_pred_candidate: Any,
        y_pred_incumbent: Any,
    ) -> MultiMetricEvaluationResult:
        """Executes full multi-metric head-to-head comparison on identical holdout partition."""
        rejection_reasons: List[str] = []
        cfg = self.config

        # ----------------------------------------------------------------------
        # 1. Input Integrity & Type Conversion
        # ----------------------------------------------------------------------
        try:
            y_t = np.asarray(y_true).ravel()
            y_c = np.asarray(y_pred_candidate).ravel()
            y_i = np.asarray(y_pred_incumbent).ravel()
        except Exception as conv_err:
            return self._build_error_result(
                f"ARRAY_CONVERSION_ERROR: Failed converting holdout arrays: {conv_err}",
                y_true,
            )

        n_samples = len(y_t)
        if len(y_c) != n_samples or len(y_i) != n_samples:
            return self._build_error_result(
                f"DIMENSION_MISMATCH: Length mismatch between y_true ({n_samples}), "
                f"y_cand ({len(y_c)}), and y_incumb ({len(y_i)}).",
                y_t,
            )

        if np.any(np.isnan(y_t)) or np.any(np.isnan(y_c)) or np.any(np.isnan(y_i)):
            return self._build_error_result(
                "NAN_VALUES_DETECTED: Holdout labels or predictions contain NaN.",
                y_t,
            )

        unique_classes = np.unique(y_t)
        k_classes = len(unique_classes)
        class_counts = {int(k): int(np.sum(y_t == k)) for k in unique_classes}

        holdout_summary = {
            "n_samples": n_samples,
            "num_classes": k_classes,
            "classes": [int(k) for k in unique_classes],
            "class_counts": class_counts,
        }

        # ----------------------------------------------------------------------
        # 2. Minimum Data Adequacy Verification
        # ----------------------------------------------------------------------
        if k_classes < 2:
            rejection_reasons.append(
                f"INSUFFICIENT_CLASSES: Holdout has {k_classes} class ({unique_classes.tolist()}). "
                "Multi-metric evaluation requires at least 2 distinct classes."
            )

        if n_samples < cfg.min_holdout_samples:
            rejection_reasons.append(
                f"INSUFFICIENT_HOLDOUT_SAMPLES: Holdout sample count ({n_samples}) is below "
                f"configured minimum ({cfg.min_holdout_samples})."
            )

        min_support_found = min(class_counts.values()) if class_counts else 0
        if min_support_found < cfg.min_class_support:
            rejection_reasons.append(
                f"INSUFFICIENT_CLASS_SUPPORT: Class with minimum support has {min_support_found} samples; "
                f"configured minimum per-class floor is {cfg.min_class_support}."
            )

        if rejection_reasons:
            return MultiMetricEvaluationResult(
                passed=False,
                terminal_outcome=EvaluationOutcome.INCONCLUSIVE_INSUFFICIENT_DATA,
                primary_metric_gain=0.0,
                margin_threshold=cfg.margin_threshold,
                ci_lower=0.0,
                ci_upper=0.0,
                rejection_reasons=rejection_reasons,
                candidate_metrics={},
                baseline_metrics={},
                guardrail_checks={"status": "INCONCLUSIVE_INSUFFICIENT_DATA"},
                policy_version=cfg.policy_version,
                policy_content_hash=cfg.content_hash(),
                holdout_summary=holdout_summary,
            )

        # ----------------------------------------------------------------------
        # 3. Deterministic Point-Estimate Metrics
        # ----------------------------------------------------------------------
        cand_per_class = compute_per_class_metrics(y_t, y_c, unique_classes)
        incumb_per_class = compute_per_class_metrics(y_t, y_i, unique_classes)

        # Macro-F1
        cand_macro_f1 = float(np.mean([m["f1"] for m in cand_per_class.values()]))
        incumb_macro_f1 = float(np.mean([m["f1"] for m in incumb_per_class.values()]))
        f1_gain = round(cand_macro_f1 - incumb_macro_f1, 4)

        # Accuracy
        cand_acc = float(np.mean(y_t == y_c))
        incumb_acc = float(np.mean(y_t == y_i))
        acc_gain = round(cand_acc - incumb_acc, 4)

        # Macro-Precision
        cand_macro_prec = float(np.mean([m["precision"] for m in cand_per_class.values()]))
        incumb_macro_prec = float(np.mean([m["precision"] for m in incumb_per_class.values()]))
        prec_gain = round(cand_macro_prec - incumb_macro_prec, 4)

        # Macro-Recall
        cand_macro_rec = float(np.mean([m["recall"] for m in cand_per_class.values()]))
        incumb_macro_rec = float(np.mean([m["recall"] for m in incumb_per_class.values()]))
        rec_gain = round(cand_macro_rec - incumb_macro_rec, 4)

        # Per-class recall differences
        recall_diffs: Dict[int, float] = {}
        for k_int in cand_per_class:
            r_c = cand_per_class[k_int]["recall"]
            r_i = incumb_per_class[k_int]["recall"]
            recall_diffs[k_int] = round(r_c - r_i, 4)

        # ----------------------------------------------------------------------
        # 4. Paired Empirical Bootstrap Uncertainty
        # ----------------------------------------------------------------------
        ci_lower, ci_upper, _ = compute_paired_bootstrap_ci(
            y_true=y_t,
            y_cand=y_c,
            y_incumb=y_i,
            classes=unique_classes,
            b_replicates=cfg.bootstrap_b,
            confidence_level=cfg.confidence_level,
            seed=cfg.seed,
        )

        # ----------------------------------------------------------------------
        # 5. Guardrail Checks & Precedence Assessment
        # ----------------------------------------------------------------------
        guardrail_failures: List[str] = []
        uncertainty_failures: List[str] = []
        gain_failures: List[str] = []

        # Guardrail 1: Accuracy Floor (Delta_Acc >= -accuracy_epsilon)
        acc_passed = acc_gain >= (-cfg.accuracy_epsilon)
        if not acc_passed:
            guardrail_failures.append(
                f"ACCURACY_GUARDRAIL_VIOLATED: Candidate accuracy ({cand_acc:.4f}) regressed by "
                f"{acc_gain:+.4f} vs incumbent ({incumb_acc:.4f}), exceeding permitted epsilon (-{cfg.accuracy_epsilon:.4f})."
            )

        # Guardrail 2: Per-Class Recall Floors (Delta_R_k >= -recall_epsilon for all k)
        recall_guardrail_passed = True
        for k_int, r_diff in recall_diffs.items():
            if r_diff < (-cfg.recall_epsilon):
                recall_guardrail_passed = False
                r_c = cand_per_class[k_int]["recall"]
                r_i = incumb_per_class[k_int]["recall"]
                guardrail_failures.append(
                    f"RECALL_GUARDRAIL_VIOLATED: Class {k_int} recall regressed by {r_diff:+.4f} "
                    f"(Candidate: {r_c:.4f}, Incumbent: {r_i:.4f}), exceeding permitted floor (-{cfg.recall_epsilon:.4f})."
                )

        # Guardrail 3: Macro-Precision Floor (Delta_P >= -precision_epsilon)
        prec_passed = prec_gain >= (-cfg.precision_epsilon)
        if not prec_passed:
            guardrail_failures.append(
                f"PRECISION_GUARDRAIL_VIOLATED: Candidate macro-precision ({cand_macro_prec:.4f}) regressed by "
                f"{prec_gain:+.4f} vs incumbent ({incumb_macro_prec:.4f}), exceeding permitted epsilon (-{cfg.precision_epsilon:.4f})."
            )

        # Uncertainty Criterion: CI_lower > 0.0
        ci_passed = ci_lower > 0.0
        if not ci_passed:
            uncertainty_failures.append(
                f"UNCERTAINTY_CRITERION_FAILED: Bootstrap 95% CI lower bound ({ci_lower:+.4f}) "
                f"is <= 0.0 (CI: [{ci_lower:+.4f}, {ci_upper:+.4f}]). Improvement is not statistically distinguishable from zero."
            )

        # Primary Gain Criterion: Delta_F1 >= margin_threshold
        gain_passed = f1_gain >= cfg.margin_threshold
        if not gain_passed:
            gain_failures.append(
                f"INSUFFICIENT_GAIN: Candidate Macro-F1 ({cand_macro_f1:.4f}) gain ({f1_gain:+.4f}) "
                f"is below required margin threshold (+{cfg.margin_threshold:.4f}) compared to incumbent ({incumb_macro_f1:.4f})."
            )

        # ----------------------------------------------------------------------
        # 6. Terminal Decision State Resolution (Strict Precedence)
        # ----------------------------------------------------------------------
        if guardrail_failures:
            terminal_outcome = EvaluationOutcome.REJECTED_GUARDRAIL_REGRESSION
            all_rejections = guardrail_failures + uncertainty_failures + gain_failures
            passed = False
        elif uncertainty_failures:
            terminal_outcome = EvaluationOutcome.REJECTED_UNCERTAINTY
            all_rejections = uncertainty_failures + gain_failures
            passed = False
        elif gain_failures:
            terminal_outcome = EvaluationOutcome.REJECTED_INSUFFICIENT_GAIN
            all_rejections = gain_failures
            passed = False
        else:
            terminal_outcome = EvaluationOutcome.PASSED
            all_rejections = []
            passed = True

        candidate_metrics_payload = {
            "macro_f1": round(cand_macro_f1, 4),
            "accuracy": round(cand_acc, 4),
            "macro_precision": round(cand_macro_prec, 4),
            "macro_recall": round(cand_macro_rec, 4),
            "per_class": cand_per_class,
        }

        baseline_metrics_payload = {
            "macro_f1": round(incumb_macro_f1, 4),
            "accuracy": round(incumb_acc, 4),
            "macro_precision": round(incumb_macro_prec, 4),
            "macro_recall": round(incumb_macro_rec, 4),
            "per_class": incumb_per_class,
            "paired_deltas": {
                "macro_f1": f1_gain,
                "accuracy": acc_gain,
                "macro_precision": prec_gain,
                "macro_recall": rec_gain,
                "per_class_recall": recall_diffs,
            },
            "bootstrap": {
                "b_replicates": cfg.bootstrap_b,
                "confidence_level": cfg.confidence_level,
                "seed": cfg.seed,
                "ci_lower": round(ci_lower, 4),
                "ci_upper": round(ci_upper, 4),
            },
            "evaluation_policy_version": cfg.policy_version,
            "policy_content_hash": cfg.content_hash(),
            "terminal_outcome": terminal_outcome,
        }

        guardrail_checks_payload = {
            "accuracy_passed": acc_passed,
            "recall_floor_passed": recall_guardrail_passed,
            "precision_passed": prec_passed,
            "ci_passed": ci_passed,
            "gain_passed": gain_passed,
            "epsilon_accuracy": cfg.accuracy_epsilon,
            "epsilon_recall": cfg.recall_epsilon,
            "epsilon_precision": cfg.precision_epsilon,
            "margin_threshold": cfg.margin_threshold,
        }

        return MultiMetricEvaluationResult(
            passed=passed,
            terminal_outcome=terminal_outcome,
            primary_metric_gain=f1_gain,
            margin_threshold=cfg.margin_threshold,
            ci_lower=ci_lower,
            ci_upper=ci_upper,
            rejection_reasons=all_rejections,
            candidate_metrics=candidate_metrics_payload,
            baseline_metrics=baseline_metrics_payload,
            guardrail_checks=guardrail_checks_payload,
            policy_version=cfg.policy_version,
            policy_content_hash=cfg.content_hash(),
            holdout_summary=holdout_summary,
        )

    def _build_error_result(self, error_msg: str, y_true: Any) -> MultiMetricEvaluationResult:
        n_samples = len(y_true) if hasattr(y_true, "__len__") else 0
        return MultiMetricEvaluationResult(
            passed=False,
            terminal_outcome=EvaluationOutcome.INCONCLUSIVE_EVALUATION_ERROR,
            primary_metric_gain=0.0,
            margin_threshold=self.config.margin_threshold,
            ci_lower=0.0,
            ci_upper=0.0,
            rejection_reasons=[error_msg],
            candidate_metrics={},
            baseline_metrics={},
            guardrail_checks={"status": "INCONCLUSIVE_EVALUATION_ERROR"},
            policy_version=self.config.policy_version,
            policy_content_hash=self.config.content_hash(),
            holdout_summary={"n_samples": n_samples},
        )


# Global policy singleton with calibrated provisional parameters
default_evaluation_policy = MultiMetricEvaluationPolicy()


# ==============================================================================
# Bootstrap Gate for the first champion of a project (decision U10, 2026-10-29)
# ==============================================================================
# A project's first model becomes champion only if it beats the trivial majority-class
# predictor (majority class taken from the TRAINING labels) on its own holdout with a
# paired-bootstrap 95% CI on Delta macro-F1 strictly above zero, under the same data
# adequacy rules as multi_metric_v1.

@dataclass(frozen=True)
class BootstrapGateConfig:
    # U15 (2026-11-03): chance-level baseline. bootstrap_majority_v1 compared against always predicting the majority
    # class, whose macro-F1 is far below chance, and passed models trained on pure noise about 2 times in 3.
    policy_version: str = "bootstrap_chance_v1"
    bootstrap_b: int = 1000
    confidence_level: float = 0.95
    seed: int = 42
    min_holdout_samples: int = 20
    min_class_support: int = 5

    def content_hash(self) -> str:
        canonical = json.dumps(asdict(self), sort_keys=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def chance_macro_f1(class_freq_true: Sequence[float], class_freq_guess: Sequence[float]) -> float:
    """Expected macro-F1 of guessing each class at random with frequency q_k when it truly occurs with frequency p_k:
    precision_k = p_k and recall_k = q_k, so F1_k = 2 p_k q_k / (p_k + q_k)."""
    p, q = np.asarray(class_freq_true, float), np.asarray(class_freq_guess, float)
    with np.errstate(invalid="ignore", divide="ignore"):
        f1 = np.where(p + q > 0, 2 * p * q / (p + q), 0.0)
    return float(np.mean(f1))


def evaluate_bootstrap_gate(
    y_true: Any,
    y_pred_model: Any,
    majority_class: int,
    config: Optional[BootstrapGateConfig] = None,
    class_prior: Optional[Sequence[float]] = None,
) -> Dict[str, Any]:
    """Decides whether a project's first model may become champion (U15, bootstrap_chance_v1).

    The model passes only if the 95% percentile-bootstrap lower bound of its holdout macro-F1 exceeds the expected
    macro-F1 of chance: guessing each class with its training frequency (`class_prior`; the holdout frequencies when
    not given). `majority_class` is kept for the record."""
    cfg = config or BootstrapGateConfig()
    y_t = np.asarray(y_true).ravel().astype(int)
    y_m = np.asarray(y_pred_model).ravel().astype(int)
    classes = np.unique(y_t)
    class_counts = {int(k): int(np.sum(y_t == k)) for k in classes}
    reasons: List[str] = []
    if len(y_m) != len(y_t):
        reasons.append(f"DIMENSION_MISMATCH: {len(y_t)} labels vs {len(y_m)} predictions.")
    if len(classes) < 2:
        reasons.append(f"INSUFFICIENT_CLASSES: holdout has {len(classes)} class.")
    if len(y_t) < cfg.min_holdout_samples:
        reasons.append(f"INSUFFICIENT_HOLDOUT_SAMPLES: {len(y_t)} < {cfg.min_holdout_samples}.")
    if class_counts and min(class_counts.values()) < cfg.min_class_support:
        reasons.append(f"INSUFFICIENT_CLASS_SUPPORT: minimum class support {min(class_counts.values())} < {cfg.min_class_support}.")

    result: Dict[str, Any] = {
        "policy_version": cfg.policy_version,
        "policy_content_hash": cfg.content_hash(),
        "majority_class": int(majority_class),
        "holdout_summary": {"n_samples": int(len(y_t)), "class_counts": class_counts},
    }
    if reasons:
        result.update(passed=False, terminal_outcome=EvaluationOutcome.INCONCLUSIVE_INSUFFICIENT_DATA,
                      rejection_reasons=reasons, model_macro_f1=None, baseline_macro_f1=None,
                      gain=None, ci_lower=None, ci_upper=None)
        return result

    model_f1 = float(np.mean([m["f1"] for m in compute_per_class_metrics(y_t, y_m, classes).values()]))
    n_cls = int(max(classes.max(), y_m.max()) + 1)
    p_true = np.bincount(y_t, minlength=n_cls) / len(y_t)
    prior = np.asarray(class_prior, float) if class_prior is not None else p_true
    prior = np.pad(prior, (0, max(0, n_cls - len(prior))))[:n_cls]
    base_f1 = chance_macro_f1(p_true[classes], prior[classes])
    idx = np.random.default_rng(cfg.seed).integers(0, len(y_t), size=(cfg.bootstrap_b, len(y_t)))
    gains = _macro_f1_replicates(y_t, y_m, idx, classes) - base_f1
    alpha = 1.0 - cfg.confidence_level
    ci_lower = float(np.percentile(gains, 100.0 * alpha / 2.0))
    ci_upper = float(np.percentile(gains, 100.0 * (1.0 - alpha / 2.0)))
    passed = ci_lower > 0.0
    result.update(
        baseline="chance_by_class_frequency",
        passed=passed,
        terminal_outcome=EvaluationOutcome.PASSED if passed else EvaluationOutcome.REJECTED_UNCERTAINTY,
        rejection_reasons=[] if passed else [
            f"BOOTSTRAP_GATE_FAILED: 95% CI lower bound of macro-F1 gain over chance ({ci_lower:+.4f}) is not above 0 "
            f"(model {model_f1:.4f} vs chance {base_f1:.4f})."
        ],
        model_macro_f1=round(model_f1, 4),
        baseline_macro_f1=round(base_f1, 4),
        gain=round(model_f1 - base_f1, 4),
        ci_lower=round(ci_lower, 4),
        ci_upper=round(ci_upper, 4),
    )
    return result


# ==============================================================================
# Evidence confidence Q_t (decision U3, 2026-10-29)
# ==============================================================================
# Benefit evidence is resampled (B=1000, seed 42) and summarised as 101 quantiles (0..100th percentile).
# The policy uses the one-sided lower confidence bound of each action's benefit (lower-bound utility), and
# reports Q = bootstrap probability that the benefit exceeds the action's break-even point.

QUANTILE_GRID = np.linspace(0.0, 100.0, 101)


def _macro_f1_replicates(y_true: np.ndarray, y_pred: np.ndarray, idx: np.ndarray, classes: np.ndarray) -> np.ndarray:
    yt, yp = y_true[idx], y_pred[idx]
    total = np.zeros(idx.shape[0], dtype=np.float64)
    for k in classes:
        tp = np.sum((yt == k) & (yp == k), axis=1)
        fp = np.sum((yt != k) & (yp == k), axis=1)
        fn = np.sum((yt == k) & (yp != k), axis=1)
        denom = 2 * tp + fp + fn
        total += np.divide(2.0 * tp, denom, out=np.zeros(idx.shape[0], dtype=np.float64), where=denom > 0)
    return total / len(classes)


def bootstrap_degradation(
    y_true: Any, y_pred: Any, baseline_macro_f1: float, b_replicates: int = 1000, seed: int = 42,
) -> Dict[str, Any]:
    """Bootstrap distribution of the ABSOLUTE degradation baseline - macroF1_batch (decision U5)."""
    y_t, y_p = np.asarray(y_true).ravel().astype(int), np.asarray(y_pred).ravel().astype(int)
    classes = np.unique(np.concatenate([y_t, y_p]))
    idx = np.random.default_rng(seed).integers(0, len(y_t), size=(b_replicates, len(y_t)))
    reps = float(baseline_macro_f1) - _macro_f1_replicates(y_t, y_p, idx, classes)
    return {
        "metric": "macro_f1_degradation_absolute",
        "b_replicates": b_replicates,
        "seed": seed,
        "quantiles": [round(float(q), 6) for q in np.percentile(reps, QUANTILE_GRID)],
    }


def bootstrap_gain(
    y_true: Any, y_pred_candidate: Any, y_pred_incumbent: Any,
    b_replicates: int = 1000, seed: int = 42,
) -> Dict[str, Any]:
    """Paired bootstrap of the ABSOLUTE gain macroF1_candidate - macroF1_incumbent on identical resampled rows."""
    y_t = np.asarray(y_true).ravel().astype(int)
    y_c = np.asarray(y_pred_candidate).ravel().astype(int)
    y_i = np.asarray(y_pred_incumbent).ravel().astype(int)
    classes = np.unique(np.concatenate([y_t, y_c, y_i]))
    idx = np.random.default_rng(seed).integers(0, len(y_t), size=(b_replicates, len(y_t)))
    reps = _macro_f1_replicates(y_t, y_c, idx, classes) - _macro_f1_replicates(y_t, y_i, idx, classes)
    return {
        "metric": "macro_f1_gain_absolute",
        "b_replicates": b_replicates,
        "seed": seed,
        "quantiles": [round(float(q), 6) for q in np.percentile(reps, QUANTILE_GRID)],
    }
