"""Promotion gate alternatives (protocol_v1_1.yaml, U17).

Each gate answers one question: may this candidate replace the champion, given both models' predictions on the same
labelled rows? G0 always says yes, G1 is the platform's multi_metric_v1, and G5 is G4 applied by the caller to the
batch after the one that triggered the adaptation.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Dict, Tuple

import numpy as np

from amda.services.candidate_evaluation_policy import (
    MultiMetricEvaluationPolicy, MultiMetricPolicyConfig, compute_paired_bootstrap_ci,
)

GATES = ("G0", "G1", "G2", "G3", "G4", "G5")
NON_INFERIORITY_MARGIN = 0.05
ONE_SIDED = 5.0   # percentile of a one-sided 95% bound


@dataclass(frozen=True)
class GateDecision:
    passed: bool
    reason: str


def _rates(y: np.ndarray, p: np.ndarray, classes: np.ndarray) -> Dict[str, np.ndarray]:
    """Metrics of each row of label/prediction replicates, shape (B,) or (B, K) for per-class recall."""
    acc = (y == p).mean(axis=1)
    f1, prec, rec = [], [], []
    for k in classes:
        tp = ((y == k) & (p == k)).sum(axis=1).astype(float)
        pred, true = (p == k).sum(axis=1), (y == k).sum(axis=1)
        f1.append(np.divide(2 * tp, pred + true, out=np.zeros_like(tp), where=(pred + true) > 0))
        prec.append(np.divide(tp, pred, out=np.zeros_like(tp), where=pred > 0))
        rec.append(np.divide(tp, true, out=np.zeros_like(tp), where=true > 0))
    return {"accuracy": acc, "macro_f1": np.mean(f1, axis=0), "precision": np.mean(prec, axis=0),
            "recall": np.stack(rec, axis=1)}


def _adaptive(y: np.ndarray, c: np.ndarray, i: np.ndarray, classes: np.ndarray, cfg: MultiMetricPolicyConfig) -> GateDecision:
    """G4: a point gain of at least the margin, and no guardrail regression larger than its tolerance with 95% confidence."""
    one = lambda p: _rates(y[None, :], p[None, :], classes)["macro_f1"][0]
    if one(c) - one(i) < cfg.margin_threshold:
        return GateDecision(False, "insufficient_gain")
    idx = np.random.default_rng(cfg.seed).integers(0, len(y), size=(cfg.bootstrap_b, len(y)))
    rc, ri = _rates(y[idx], c[idx], classes), _rates(y[idx], i[idx], classes)
    upper = lambda m: np.percentile(rc[m] - ri[m], 100.0 - ONE_SIDED, axis=0)
    for metric, tolerance in (("accuracy", cfg.accuracy_epsilon), ("precision", cfg.precision_epsilon),
                              ("recall", cfg.recall_epsilon)):
        if np.any(upper(metric) < -tolerance):
            return GateDecision(False, f"significant_{metric}_regression")
    return GateDecision(True, "passed")


def evaluate_gate(gate: str, y_true: Any, y_candidate: Any, y_incumbent: Any) -> GateDecision:
    if gate not in GATES:
        raise ValueError(f"Unknown gate '{gate}'. Supported: {GATES}")
    if gate == "G0":
        return GateDecision(True, "ungated")
    y, c, i = (np.asarray(v).ravel().astype(int) for v in (y_true, y_candidate, y_incumbent))
    cfg = MultiMetricPolicyConfig()
    if gate == "G1":
        res = MultiMetricEvaluationPolicy(cfg).evaluate(y, c, i)
        return GateDecision(bool(res.passed), str(res.terminal_outcome))
    classes, support = np.unique(y, return_counts=True)
    if len(classes) < 2 or len(y) < cfg.min_holdout_samples or support.min() < cfg.min_class_support:
        return GateDecision(False, "insufficient_data")
    if gate in ("G4", "G5"):
        return _adaptive(y, c, i, classes, cfg)
    ci_lower, _, diffs = compute_paired_bootstrap_ci(y, c, i, classes, cfg.bootstrap_b, cfg.confidence_level, cfg.seed)
    if gate == "G3":
        ok = float(np.percentile(diffs, ONE_SIDED)) > -NON_INFERIORITY_MARGIN
        return GateDecision(ok, "passed" if ok else "not_shown_non_inferior")
    f1 = _rates(y[None, :], c[None, :], classes)["macro_f1"][0] - _rates(y[None, :], i[None, :], classes)["macro_f1"][0]
    if f1 < cfg.margin_threshold:
        return GateDecision(False, "insufficient_gain")
    return GateDecision(ci_lower > 0, "passed" if ci_lower > 0 else "uncertain_gain")


def error_counts(records: Any) -> Tuple[int, int, int, int]:
    """(beneficial, beneficial rejected, harmful, harmful promoted) from (promoted, later gain) pairs."""
    rows = list(records)
    good, bad = [p for p, g in rows if g > 0], [p for p, g in rows if g < 0]
    return len(good), sum(not p for p in good), len(bad), sum(bool(p) for p in bad)
