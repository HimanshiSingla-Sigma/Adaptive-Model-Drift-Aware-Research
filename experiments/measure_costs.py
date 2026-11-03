"""Measures the per-action adaptation cost c(a) and validates the measurement (protocol_v1_1.yaml, amendment U14).

c(a) = CPU time to execute action a end to end / CPU time of RETRAIN on the same batch, same learner; the reported
cost is the median of these per-batch ratios. Each action is timed exactly as the experiment runner executes it:

    RETRAIN  fit a candidate on the batch (80%), serialise it, predict the holdout with candidate and incumbent, gate
    UPDATE   copy the incumbent, partial_fit on the batch (80%), serialise it, predict the holdout with both, gate
    REUSE    load an archived model from disk, predict the batch with it and with the incumbent, gate

Validation (criteria fixed in U14 before measuring): repeatability, a known-answer test of the timer, agreement
between the CPU clock and the wall clock, and the scaling of time with batch size against algorithmic complexity.

Usage: python experiments/measure_costs.py   -> experiments/results/costs_v1/costs.json
"""

from __future__ import annotations

import os

# Single-threaded numerics so that CPU time reflects one core's work
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_v] = "1"

import copy
import json
import platform
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Dict, List, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amda_experiments as E  # noqa: E402  (also forces in-memory persistence)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "experiments/results/costs_v1"
REPS = 3
SEED = 42
SCALING_SIZES = (100, 200, 400, 800, 1600, 3200)
KINDS = ("rf", "gb", "lr", "dt", "sgd")   # every estimator the platform can train
TREE_KINDS = ("rf", "gb", "dt")          # training time ~ n log n; the others ~ n
CRITERIA = {"repeatability_cv": 0.10, "known_answer_error": 0.05, "timer_overhead_share": 0.01,
            "clock_agreement": 0.15, "slope_rf_retrain": (0.9, 1.5), "slope_linear": (0.7, 1.3)}


def timed(fn: Callable[[], None]) -> Tuple[float, float]:
    c0, w0 = time.process_time(), time.perf_counter()
    fn()
    return time.process_time() - c0, time.perf_counter() - w0


# ----------------------------------------------------------------------------
# The three actions, end to end
# ----------------------------------------------------------------------------
def act_retrain(kind: str, champ, batch: pd.DataFrame, f: List[str], tmp: Path) -> Callable[[], None]:
    def run() -> None:
        cand, _train, hold = E.fit_on_window(kind, SEED, batch, f, "y")
        if cand is None:
            raise ValueError("untrainable batch")
        joblib.dump(cand, tmp / "candidate.joblib")
        E.gate(hold["y"].to_numpy(), cand.predict(hold[f]), champ.predict(hold[f]))
    return run


def act_update(champ, batch: pd.DataFrame, f: List[str], tmp: Path) -> Callable[[], None]:
    def run() -> None:
        y = batch["y"].to_numpy()
        train, hold = train_test_split(batch, test_size=E.HOLDOUT_FRACTION, stratify=y, random_state=SEED)
        cand = copy.deepcopy(champ)
        cand[-1].partial_fit(cand[:-1].transform(train[f]), train["y"].to_numpy(), classes=np.array([0, 1]))
        joblib.dump(cand, tmp / "candidate.joblib")
        E.gate(hold["y"].to_numpy(), cand.predict(hold[f]), champ.predict(hold[f]))
    return run


def act_reuse(champ, archived_path: Path, batch: pd.DataFrame, f: List[str]) -> Callable[[], None]:
    def run() -> None:
        hist = joblib.load(archived_path)
        E.gate(batch["y"].to_numpy(), hist.predict(batch[f]), champ.predict(batch[f]))
    return run


def trainable(batch: pd.DataFrame) -> bool:
    y = batch["y"].to_numpy()
    return len(np.unique(y)) >= 2 and np.bincount(y).min() >= 2


def setup(kind: str, stream: E.Stream, tmp: Path):
    """Incumbent trained on the stream's initial window; an archived model trained on a different window."""
    f = stream.features
    champ, _, _ = E.fit_on_window(kind, SEED, stream.initial, f, "y")
    other = pd.concat(stream.batches[:3], ignore_index=True)
    archived, _, _ = E.fit_on_window(kind, SEED + 1, other, f, "y")
    path = tmp / f"archived_{kind}.joblib"
    joblib.dump(archived, path)
    return champ, path


def actions_for(kind: str, champ, path: Path, batch: pd.DataFrame, f: List[str], tmp: Path) -> Dict[str, Callable[[], None]]:
    acts = {"RETRAIN": act_retrain(kind, champ, batch, f, tmp), "REUSE": act_reuse(champ, path, batch, f)}
    if kind == "sgd":
        acts["UPDATE"] = act_update(champ, batch, f, tmp)
    return acts


# ----------------------------------------------------------------------------
# Measurement over the monitoring batches
# ----------------------------------------------------------------------------
def measure_stream(stream: E.Stream, kind: str, tmp: Path) -> List[Dict]:
    champ, path = setup(kind, stream, tmp)
    f = stream.features
    for fn in actions_for(kind, champ, path, stream.batches[0], f, tmp).values():   # warm-up, discarded
        fn()
    rows = []
    for t, batch in enumerate(stream.batches):
        if not trainable(batch):
            continue
        rec = {"stream": stream.name, "model": kind, "t": t, "n": len(batch)}
        for name, fn in actions_for(kind, champ, path, batch, f, tmp).items():
            reps = [timed(fn) for _ in range(REPS)]
            cpu = [r[0] for r in reps]
            rec[f"{name}_cpu"] = float(np.median(cpu))
            rec[f"{name}_wall"] = float(np.median([r[1] for r in reps]))
            rec[f"{name}_cv"] = float(np.std(cpu, ddof=1) / np.mean(cpu)) if np.mean(cpu) > 0 else 0.0
        rows.append(rec)
    return rows


# ----------------------------------------------------------------------------
# Validation checks
# ----------------------------------------------------------------------------
def known_answer_test() -> Dict:
    """Doubling a fixed CPU workload must double its measured time (linearity of the clock), and the timer's own
    overhead must be negligible."""
    def work(k: int) -> Callable[[], None]:
        def run() -> None:
            s = 0
            for i in range(200_000 * k):
                s += i * i
        return run
    timed(work(1))
    one = float(np.median([timed(work(1))[0] for _ in range(15)]))
    four = float(np.median([timed(work(4))[0] for _ in range(15)]))
    overhead = float(np.median([timed(lambda: None)[0] for _ in range(1000)]))
    sleep_cpu, sleep_wall = timed(lambda: time.sleep(0.2))
    return {"reference_1x_cpu_s": one, "measured_4x_cpu_s": four, "expected_4x_cpu_s": 4 * one,
            "relative_error": abs(four - 4 * one) / (4 * one), "timer_overhead_s": overhead,
            "sleep_0.2s_cpu": sleep_cpu, "sleep_0.2s_wall": sleep_wall}


def scaling_test(elec2: E.Stream, tmp: Path) -> Dict:
    rest = pd.concat(elec2.batches, ignore_index=True)
    f = elec2.features
    out = {}
    for kind in KINDS:
        champ, path = setup(kind, elec2, tmp)
        series: Dict[str, List[float]] = {}
        for n in SCALING_SIZES:
            batch = rest.iloc[:n].reset_index(drop=True)
            acts = actions_for(kind, champ, path, batch, f, tmp)
            for name, fn in acts.items():
                fn()   # warm-up at this size
                series.setdefault(name, []).append(float(np.median([timed(fn)[0] for _ in range(5)])))
        for name, ts in series.items():
            slope = float(np.polyfit(np.log(SCALING_SIZES), np.log(ts), 1)[0])
            out[f"{kind}_{name}"] = {"sizes": list(SCALING_SIZES), "cpu_s": ts, "loglog_slope": slope}
    return out


def slope_range(name: str) -> Tuple[float, float]:
    kind, action = name.split("_", 1)
    return CRITERIA["slope_rf_retrain"] if (kind in TREE_KINDS and action == "RETRAIN") else CRITERIA["slope_linear"]


def affine_fits(scaling: Dict) -> Dict:
    """Post hoc (not in U14): time = fixed + b * g(n), with g(n) = n log n for tree training and n otherwise."""
    out = {}
    for name, s in scaling.items():
        n, t = np.array(s["sizes"], float), np.array(s["cpu_s"])
        tree_fit = name.split("_", 1)[0] in TREE_KINDS and name.endswith("RETRAIN")
        g = n * np.log(n) if tree_fit else n
        X = np.column_stack([np.ones_like(g), g])
        coef, *_ = np.linalg.lstsq(X, t, rcond=None)
        pred = X @ coef
        g336 = 336 * np.log(336) if tree_fit else 336
        out[name] = {"model": "fixed + b*n*log(n)" if tree_fit else "fixed + b*n", "fixed_s": float(coef[0]), "b": float(coef[1]),
                     "r2": float(1 - ((t - pred) ** 2).sum() / ((t - t.mean()) ** 2).sum()),
                     "fixed_share_at_336_rows": float(coef[0] / (coef[0] + coef[1] * g336))}
    return out


def summarise(rows: List[Dict]) -> Dict:
    df = pd.DataFrame(rows)
    res = {}
    for kind in sorted(df.model.unique()):
        d = df[df.model == kind]
        costs = {"RETRAIN": 1.0}
        detail = {}
        for a in ("UPDATE", "REUSE"):
            if f"{a}_cpu" not in d or d[f"{a}_cpu"].isna().all():
                continue
            cpu_ratio = (d[f"{a}_cpu"] / d["RETRAIN_cpu"]).dropna()
            wall_ratio = (d[f"{a}_wall"] / d["RETRAIN_wall"]).dropna()
            costs[a] = round(float(cpu_ratio.median()), 4)
            detail[a] = {
                "cpu_ratio_median": float(cpu_ratio.median()),
                "cpu_ratio_iqr": [float(cpu_ratio.quantile(0.25)), float(cpu_ratio.quantile(0.75))],
                "wall_ratio_median": float(wall_ratio.median()),
                "by_stream": {s: float((g[f"{a}_cpu"] / g["RETRAIN_cpu"]).median()) for s, g in d.groupby("stream")},
            }
        cvs = [c for c in d.columns if c.endswith("_cv")]
        res[kind] = {
            "costs": costs, "detail": detail, "batches": int(len(d)),
            # actions this estimator cannot perform (e.g. UPDATE for a Random Forest) are left out, not stored as NaN
            "median_cpu_s": {c.replace("_cpu", ""): float(d[c].median()) for c in d.columns
                             if c.endswith("_cpu") and d[c].notna().any()},
            "repeatability_median_cv": float(np.nanmedian(d[cvs].to_numpy())),
        }
    return res


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    elec2 = E.elec2_stream(ROOT / "data/external/elec2/electricity-normalized.csv")
    s1 = E.synthetic_stream("S1_STABLE", SEED)
    started = time.perf_counter()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ka = known_answer_test()
        rows = []
        for kind in KINDS:
            for stream in (elec2, s1):
                rows += measure_stream(stream, kind, tmp)
                print(f"measured {kind} on {stream.name}", flush=True)
        scaling = scaling_test(elec2, tmp)
    summary = summarise(rows)

    cheapest = min(v for k in summary.values() for a, v in k["median_cpu_s"].items())
    checks = {
        "repeatability": {k: {"median_cv": v["repeatability_median_cv"], "pass": v["repeatability_median_cv"] < CRITERIA["repeatability_cv"]} for k, v in summary.items()},
        "known_answer": {"relative_error": ka["relative_error"], "pass": ka["relative_error"] < CRITERIA["known_answer_error"]},
        "timer_overhead": {"share_of_cheapest_action": ka["timer_overhead_s"] / cheapest, "pass": ka["timer_overhead_s"] / cheapest < CRITERIA["timer_overhead_share"]},
        "clock_agreement": {f"{k}_{a}": {"cpu": d["cpu_ratio_median"], "wall": d["wall_ratio_median"],
                                         "rel_diff": abs(d["cpu_ratio_median"] - d["wall_ratio_median"]) / d["cpu_ratio_median"],
                                         "pass": abs(d["cpu_ratio_median"] - d["wall_ratio_median"]) / d["cpu_ratio_median"] < CRITERIA["clock_agreement"]}
                            for k, v in summary.items() for a, d in v["detail"].items()},
        "scaling": {name: {"slope": s["loglog_slope"],
                           "range": slope_range(name),
                           "pass": slope_range(name)[0] <= s["loglog_slope"] <= slope_range(name)[1]}
                    for name, s in scaling.items()},
    }
    report = {
        "protocol": "protocol_v1_1.yaml#U14_measured_costs", "seed": SEED, "repetitions": REPS,
        "streams": ["ELEC2 (336-row batches)", "S1_STABLE (500-row batches)"], "costs": {k: v["costs"] for k, v in summary.items()},
        "lambda": {"value": 0.05 / (0.10 * 1.0), "derivation": "tau_perf_moderate / (tau_perf_severe * c(RETRAIN)) = 0.05 / (0.10 * 1)"},
        "summary": summary, "known_answer": ka, "scaling": scaling, "checks": checks, "criteria": CRITERIA,
        "post_hoc_scaling": {"note": "Not pre-registered. The U14 power-law criterion assumes time grows only with batch size; "
                                     "each action also has a size-independent overhead (gate bootstrap, serialisation). "
                                     "Fitted to the same scaling measurements.", "fits": affine_fits(scaling)},
        "environment": {"python": platform.python_version(), "machine": platform.machine(), "processor": platform.processor(),
                        "threads": 1}, "elapsed_s": round(time.perf_counter() - started, 1),
    }
    (OUT / "costs.json").write_text(json.dumps(report, indent=2))
    pd.DataFrame(rows).to_csv(OUT / "per_batch_times.csv", index=False)
    print(json.dumps({"costs": report["costs"], "checks": checks}, indent=2))


if __name__ == "__main__":
    main()
