"""Action-specific benefit (U16) x promotion gate (U17) study. Rules, seeds and selection criterion: protocol_v1_1.yaml.

  python experiments/benefit_gate_study.py dev      -> 5 benefit settings x 6 gates on development data; picks one
  python experiments/benefit_gate_study.py heldout  -> the picked setting, v1.2 and the baselines on held-out data

Results: experiments/results/benefit_gate_v1/{dev,heldout}.jsonl and *_summary.json
"""

from __future__ import annotations
import argparse
import copy
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amda_experiments as E  # noqa: E402  (forces in-memory persistence before the platform is imported)

import numpy as np  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402

from amda.policy.action_benefit import RecoveryHistory  # noqa: E402
from amda.policy.amda_policy import decide, load_policy_config, lower_bound, replace_state  # noqa: E402
from amda.services.promotion_gates import GATES, error_counts, evaluate_gate  # noqa: E402

OUT = E.ROOT / "experiments/results/benefit_gate_v1"
ELEC2 = E.ROOT / "data/external/elec2/electricity-normalized.csv"
STREAMS = ("ELEC2", *E.SCENARIOS)
MODELS = ("rf", "sgd")
SPLIT = 65                                   # ELEC2: batches 0-64 development, 65-129 held out
DEV_SEEDS = (3001, 3002, 3003)
HELD_SEEDS = tuple(range(4001, 4021))
HELD_SEEDS_ELEC2 = HELD_SEEDS[:5]
ETA = 0.05                                   # lambda * tau
BENEFITS: Dict[str, Optional[Tuple[float, float]]] = {   # name -> (m0, gamma); order = simplest first
    "off": None, "m1_g98": (1, 0.98), "m3_g98": (3, 0.98), "m1_g90": (1, 0.90), "m3_g90": (3, 0.90)}
BASELINES = ("B0", "B1", "B2", "B3", "B4")


def baseline_action(name: str, state: Any, t: int, loss_lb: float) -> str:
    if name == "B0":
        return "SKIP"
    if name in ("B4", "B4G"):
        return "RETRAIN" if loss_lb > 0.05 else "SKIP"
    return E.choose(name, state, t, None)


def eligible_archive(archive: List[E.Deployed], batch: Any, features: List[str]) -> List[E.Deployed]:
    """Models outside their own no-drift distance can never be reused; dropping them here only saves their bootstrap."""
    return [k for k in archive if E.distance(k.reference, batch, features) < E.thresholds(len(k.reference), len(batch))[0]]


def add_missing_classes(clf: Any, classes: np.ndarray) -> None:
    """Lets a linear SGD model trained on a batch without some class learn it later (scikit-learn refuses new classes).
    A new class starts with zero weights and the lowest existing intercept. No effect if the model knows them all."""
    if np.array_equal(clf.classes_, classes):
        return
    coef, intercept = clf.coef_, clf.intercept_
    if len(clf.classes_) == 2:                       # scikit-learn stores one row for a binary model
        coef, intercept = np.vstack([-coef, coef]), np.concatenate([-intercept, intercept])
    known = np.searchsorted(classes, clf.classes_)
    new_coef, new_intercept = np.zeros((len(classes), coef.shape[1])), np.full(len(classes), intercept.min())
    new_coef[known], new_intercept[known] = coef, intercept
    clf.classes_, clf.coef_, clf.intercept_ = classes.copy(), new_coef, new_intercept


def candidate_for(action: str, kind: str, seed: int, champ: E.Deployed, batch: Any, f: List[str], tgt: str, t: int,
                  classes: np.ndarray):
    """The trained candidate and its holdout rows; (None, None) if the batch cannot be split."""
    if action == "RETRAIN":
        model, train, hold = E.fit_on_window(kind, seed, batch, f, tgt)
        if model is None:
            return None, None
    else:
        y = batch[tgt].to_numpy()
        if len(np.unique(y)) < 2 or np.unique(y, return_counts=True)[1].min() < 2:
            return None, None
        train, hold = train_test_split(batch, test_size=E.HOLDOUT_FRACTION, stratify=y, random_state=seed)
        train, hold = train.reset_index(drop=True), hold.reset_index(drop=True)
        model = copy.deepcopy(champ.model)
        add_missing_classes(model[-1], classes)
        model[-1].partial_fit(model[:-1].transform(train[f]), train[tgt].to_numpy(), classes=classes)
    base = E.macro_f1(hold[tgt].to_numpy(), model.predict(hold[f]))
    return E.Deployed(f"v{t + 1}", model, train, base, t), hold


def run(stream: E.Stream, kind: str, seed: int, policy: str, benefit: str, gate: str,
        alarm: Optional[Callable[[np.ndarray], bool]] = None) -> Dict[str, Any]:
    """policy = 'AMDA' or a baseline name; baselines promote without a gate, except B4G. `alarm` turns the run into a
    detector-triggered retraining baseline: it reads the deployed model's 0/1 errors on the batch, in row order."""
    amda, f, tgt = policy == "AMDA", stream.features, stream.target
    gate = gate if amda or policy == "B4G" else "G0"
    classes = np.unique(np.concatenate([d[tgt].unique() for d in (stream.initial, *stream.batches)]))
    cfg = load_policy_config(E.POLICY_CONFIG)
    costs = cfg.for_estimator(E.MODEL_TYPE[kind])
    model, train, hold = E.fit_on_window(kind, seed, stream.initial, f, tgt)
    champ = E.Deployed("v0", model, train, E.macro_f1(hold[tgt].to_numpy(), model.predict(hold[f])), -1)
    archive: List[E.Deployed] = []
    history = RecoveryHistory(*BENEFITS[benefit], tau=cfg.tau_perf_severe) if amda and BENEFITS[benefit] else None
    watch: List[Dict[str, Any]] = []         # executed candidates whose following batches are not labelled yet
    pending: Optional[Dict[str, Any]] = None  # G5: candidate waiting for the next batch
    rows, executions = [], []

    def promote(new: E.Deployed) -> None:
        nonlocal champ, archive
        archive = [k for k in archive if k is not new] + [champ]
        champ = new

    for t, batch in enumerate(stream.batches):
        y, x = batch[tgt].to_numpy(), batch[f]
        preds = champ.model.predict(x)
        row = {"t": t, "f1": E.macro_f1(y, preds), "action": "SKIP", "outcome": "none", "cost": 0.0}
        # Labels of batch t have arrived: score the candidates executed earlier
        for w in watch:
            gain = E.macro_f1(y, w["cand"].model.predict(x)) - E.macro_f1(y, w["old"].model.predict(x))
            if t == w["t"] + 1:
                w["rec"]["next_gain"] = gain
                if history is not None:
                    history.record(w["rec"]["action"], t, w["rec"]["predicted"], gain)
            else:
                w["rec"]["next2_gain"] = gain
        watch = [w for w in watch if t == w["t"] + 1 and gate == "G5"]
        if pending is not None:
            p, pending = pending, None
            ok = evaluate_gate("G5", y, p["cand"].model.predict(x), preds)
            p["rec"].update(promoted=ok.passed, reason=ok.reason)
            if ok.passed:
                promote(p["cand"])
                row["outcome"] = "promoted_pending"
                rows.append(row)
                continue
        if alarm is not None or policy in ("B0", "B1", "B3"):    # these policies need none of AMDA's evidence
            state, loss_lb = None, 0.0
        else:
            past = eligible_archive(archive, batch, f) if amda else []
            state, _ = E.build_state(champ, past, batch, stream, kind, preds, amda)
            loss_lb = lower_bound(state.degradation_quantiles, cfg.confidence_level)
        if alarm is not None:
            action = "RETRAIN" if alarm((preds != y).astype(int)) else "SKIP"
        elif amda:
            if history is not None:
                state = replace_state(state, recovery_fractions=history.fractions(t))
                row["rho"] = dict(state.recovery_fractions)
            decision = decide(state, cfg)
            action = decision.selected_action
        else:
            action = baseline_action(policy, state, t, loss_lb)
        row["action"], row["cost"] = action, costs.cost(action)
        if action != "SKIP":
            if action == "REUSE":
                cand = next(k for k in archive if k.version == decision.selected_model_version_id)
                hist = next(h for h in state.historical_candidates if h.model_version_id == cand.version)
                y_g, x_g, predicted = y, x, lower_bound(hist.gain_quantiles, cfg.confidence_level)
            else:
                cand, hold = candidate_for(action, kind, seed, champ, batch, f, tgt, t, classes)
                predicted = loss_lb
                if cand is not None:
                    y_g, x_g = hold[tgt].to_numpy(), hold[f]
            if cand is None:
                row["outcome"] = "infeasible"
            else:
                rec = {"t": t, "action": action, "predicted": predicted, "promoted": False, "reason": "stream_ended"}
                executions.append(rec)
                watch.append({"t": t, "cand": cand, "old": champ, "rec": rec})
                if amda and gate == "G5":
                    pending = {"cand": cand, "rec": rec}
                    row["outcome"] = "pending"
                else:
                    ok = evaluate_gate(gate, y_g, cand.model.predict(x_g), champ.model.predict(x_g))
                    rec.update(promoted=ok.passed, reason=ok.reason)
                    row["outcome"] = "promoted" if ok.passed else f"rejected:{ok.reason}"
                    if ok.passed:
                        promote(cand)
        rows.append(row)
    return {"stream": stream.name, "model": kind, "seed": seed, "policy": policy, "benefit": benefit, "gate": gate,
            "rows": rows, "executions": executions}


def job(args: Tuple[str, str, int, str, str, str, str]) -> Dict[str, Any]:
    phase, name, seed, kind, policy, benefit, gate = args
    if name == "ELEC2":
        stream = E.elec2_stream(ELEC2)
        if phase == "dev":
            stream.batches = stream.batches[:SPLIT]
    else:
        stream = E.synthetic_stream(name, seed)
    res = run(stream, kind, seed, policy, benefit, gate)
    start = SPLIT if name == "ELEC2" and phase == "heldout" else 0
    kept = [r for r in res["rows"] if r["t"] >= start]
    res["executions"] = [e for e in res["executions"] if e["t"] >= start]
    res["f1"] = float(np.mean([r["f1"] for r in kept]))
    res["cost"] = float(sum(r["cost"] for r in kept))
    res["score"] = res["f1"] - ETA * res["cost"] / len(kept)
    res["actions"] = {a: sum(r["action"] == a for r in kept) for a in ("SKIP", "REUSE", "UPDATE", "RETRAIN")}
    if phase == "dev":
        res.pop("rows")
    return res


def cells(results: List[Dict[str, Any]], key: str) -> Dict[Tuple[str, str], float]:
    out: Dict[Tuple[str, str], List[float]] = {}
    for r in results:
        out.setdefault((r["stream"], r["model"]), []).append(r[key])
    return {k: float(np.mean(v)) for k, v in out.items()}


def summarise(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in results:
        groups.setdefault(f"{r['policy']}|{r['benefit']}|{r['gate']}", []).append(r)
    table = {}
    for name, rs in groups.items():
        ex = [e for r in rs for e in r["executions"]]
        later = "next2_gain" if name.endswith("G5") else "next_gain"
        good, rejected, bad, promoted = error_counts((e["promoted"], e[later]) for e in ex if later in e)
        table[name] = {
            "score": np.mean(list(cells(rs, "score").values())), "f1": np.mean(list(cells(rs, "f1").values())),
            "cost": np.mean(list(cells(rs, "cost").values())),
            "beneficial": good, "false_rejection_rate": rejected / good if good else None,
            "harmful": bad, "false_promotion_rate": promoted / bad if bad else None,
            "cells": {"/".join(k): {m: cells(rs, m)[k] for m in ("score", "f1", "cost")} for k in cells(rs, "f1")},
        }
    return table


def execute(jobs: List[Any], path: Path, workers: int) -> List[Dict[str, Any]]:
    # Longest jobs (Random Forest on ELEC2) first, so the pool finishes evenly
    jobs = sorted(jobs, key=lambda j: (j[1] != "ELEC2", j[3] != "rf"))
    t0 = time.perf_counter()
    with ProcessPoolExecutor(workers) as pool:
        results = list(pool.map(job, jobs))
    path.write_text("".join(json.dumps(r) + "\n" for r in results))
    print(f"{len(results)} runs in {time.perf_counter() - t0:.0f}s -> {path}", flush=True)
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("phase", choices=("dev", "heldout"))
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    chosen_file = OUT / "selected.json"
    if a.phase == "dev":
        jobs = [("dev", s, seed, m, "AMDA", b, g) for s in STREAMS for m in MODELS for seed in DEV_SEEDS
                for b in BENEFITS for g in GATES]
        table = summarise(execute(jobs, OUT / "dev.jsonl", a.workers))
        order = [f"AMDA|{b}|{g}" for b in BENEFITS for g in GATES]
        best = max(order, key=lambda n: round(table[n]["score"], 6))     # max keeps the first (simplest) on ties
        _, b, g = best.split("|")
        chosen_file.write_text(json.dumps({"benefit": b, "gate": g, "dev_score": table[best]["score"]}, indent=2))
    else:
        c = json.loads(chosen_file.read_text())
        setups = list(dict.fromkeys([("AMDA", "off", "G1"), ("AMDA", c["benefit"], c["gate"]), ("AMDA", "off", c["gate"]),
                                     ("AMDA", c["benefit"], "G1"), *((p, "-", "G0") for p in BASELINES)]))
        jobs = [("heldout", s, seed, m, *setup) for s in STREAMS for m in MODELS
                for seed in (HELD_SEEDS_ELEC2 if s == "ELEC2" else HELD_SEEDS) for setup in setups
                if not (setup[0] == "B3" and m != "sgd")]
        table = summarise(execute(jobs, OUT / "heldout.jsonl", a.workers))
    (OUT / f"{a.phase}_summary.json").write_text(json.dumps(table, indent=2))
    for name, v in sorted(table.items(), key=lambda kv: -kv[1]["score"]):
        rate = lambda x: "  -  " if x is None else f"{x:.3f}"
        print(f"{name:20s} J={v['score']:.4f} F1={v['f1']:.4f} cost={v['cost']:6.2f} "
              f"false-reject={rate(v['false_rejection_rate'])} false-promote={rate(v['false_promotion_rate'])} n={len(v['cells'])}")


if __name__ == "__main__":
    main()
