"""AMDA experiment runner (protocol v1.1).

Replays a labelled data stream batch by batch for every policy variant and records what each one does and how
well its deployed model predicts. Every quantity the decision uses comes from the production code, unchanged:

    drift score s_j / D_t      services.monitoring_service.compute_distribution_distance (KS, W1, JS weights 0.4/0.3/0.3)
    severity thresholds        monitoring.calibration.calibrated_severity_thresholds (null P95 / P99, seed 42)
    degradation evidence       services.candidate_evaluation_policy.bootstrap_degradation (B=1000, seed 42)
    REUSE evidence             services.candidate_evaluation_policy.bootstrap_gain (paired, B=1000, seed 42)
    decision                   policy.amda_policy.decide / evaluate_variant (A0, A1, A2, B0, B2)
    candidate gate             services.candidate_evaluation_policy.MultiMetricEvaluationPolicy (multi_metric_v1)

Protocol (test-then-train, i.e. prequential):
    1. the deployed model predicts batch t before its labels are used  -> recorded macro-F1 / accuracy
    2. labels of batch t arrive; evidence z_t is built against the deployed model's reference data
    3. the variant chooses an action; RETRAIN / UPDATE / REUSE are executed and (for AMDA variants) gated
    4. whatever model is deployed afterwards predicts batch t + 1

Variants implemented here but not in the platform: B1 (periodic retraining) and B3 (always update), and the
execution of UPDATE (partial_fit on an SGD pipeline). The platform decides UPDATE but does not execute it.

Nothing is written to Supabase, MLflow or the model registry: persistence is forced to in-memory mode below.
"""

from __future__ import annotations

import os

# Isolation: never touch the operator's cloud resources from an experiment
os.environ["AMDA_PERSISTENCE_MODE"] = "memory"
os.environ["AMDA_STORAGE_BACKEND"] = "local"
os.environ["MLFLOW_TRACKING_URI"] = ""
for _key in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_KEY", "GROQ_API_KEY"):
    os.environ[_key] = ""

import argparse
import copy
import json
import platform
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, SGDClassifier
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from amda.monitoring.calibration import calibrated_severity_thresholds  # noqa: E402
from amda.policy.amda_policy import (  # noqa: E402
    DecisionState, HistoricalCandidate, PolicyConfig, PolicyOutcome, decide, evaluate_variant, load_policy_config,
    replace_config,
)
from amda.services.candidate_evaluation_policy import (  # noqa: E402
    MultiMetricEvaluationPolicy, MultiMetricPolicyConfig, bootstrap_degradation, bootstrap_gain,
)
from amda.services.monitoring_service import monitoring_service  # noqa: E402

POLICY_CONFIG = ROOT / "configs/policies/amda_policy_v1_1.yaml"
SEEDS = (42, 123, 456, 789, 1024)          # protocol_v1.yaml: reproducibility.seeds
WEIGHTS = (0.40, 0.30, 0.30)               # alpha_KS, beta_W1, gamma_JS
HOLDOUT_FRACTION = 0.20                    # U13: stratified 20% of the triggering batch
PERIOD_B1 = 5                              # protocol_v1.yaml: B1 period_batches
AMDA_VARIANTS = ("A0", "A1", "A2")
# Sensitivity variants (U14): A0 decisions under perturbed assumptions. RETRAIN is the cost unit, so scaling every
# cost equals scaling lambda; the cost perturbation therefore scales the relative costs of UPDATE and REUSE.
SENSITIVITY = {"A0_RC05": ("relative", 0.5), "A0_RC2": ("relative", 2.0), "A0_L025": ("lambda", 0.25), "A0_L1": ("lambda", 1.0)}
GATED = set(AMDA_VARIANTS) | set(SENSITIVITY)   # AMDA variants promote only through the candidate gate


def decision_config(cfg: PolicyConfig, variant: str) -> PolicyConfig:
    """The configuration a variant decides with (costs are always reported with the measured cfg)."""
    if variant not in SENSITIVITY:
        return cfg
    kind, x = SENSITIVITY[variant]
    if kind == "lambda":
        return replace_config(cfg, cost_lambda=x)
    scale = lambda table: tuple((a, v * x if a in ("UPDATE", "REUSE") else v) for a, v in table)
    return replace_config(cfg, cost_update=cfg.cost_update * x, cost_reuse=cfg.cost_reuse * x,
                          costs_by_estimator=tuple((e, scale(t)) for e, t in cfg.costs_by_estimator))
# Ablation A0NG: A0's decisions, but every candidate is promoted without the gate (isolates the gate's effect)


# ----------------------------------------------------------------------------
# Streams
# ----------------------------------------------------------------------------
@dataclass
class Stream:
    name: str
    features: List[str]
    initial: pd.DataFrame                  # labelled data the first champion is trained on
    batches: List[pd.DataFrame]            # monitoring batches, in order
    target: str = "y"
    drift_points: List[int] = field(default_factory=list)   # batch indices where the generating concept changes
    notes: str = ""


def elec2_stream(csv_path: Path, initial_rows: int = 1344, batch_rows: int = 336) -> Stream:
    """ELEC2 in its chronological order. 48 rows = one day; defaults: 4 weeks to train, weekly batches.
    `date` is excluded as a feature: it is a monotone time index, not a predictor."""
    df = pd.read_csv(csv_path)
    df["y"] = (df["class"].astype(str).str.upper() == "UP").astype(int)
    features = ["day", "period", "nswprice", "nswdemand", "vicprice", "vicdemand", "transfer"]
    data = df[features + ["y"]]
    initial = data.iloc[:initial_rows].reset_index(drop=True)
    rest = data.iloc[initial_rows:]
    batches = [rest.iloc[i:i + batch_rows].reset_index(drop=True) for i in range(0, len(rest) - batch_rows + 1, batch_rows)]
    return Stream("ELEC2", features, initial, batches,
                  notes=f"{len(df)} rows; initial {initial_rows}; {len(batches)} batches of {batch_rows}; date excluded")


SCENARIOS = ("S1_STABLE", "S2_COVARIATE", "S3_PRIOR", "S4_CONCEPT", "S5_RECURRING", "S6_TRANSIENT", "S7_GRADUAL")


def synthetic_stream(scenario: str, seed: int, n_batches: int = 40, batch_rows: int = 500,
                     initial_rows: int = 2000, d: int = 5, label_noise: float = 0.05) -> Stream:
    """Protocol scenarios 1-7 with known ground truth. y = 1[w.x + noise > 0]; concept B flips two weights."""
    rng = np.random.default_rng(seed)
    w_a = np.array([1.5, -1.0, 0.8, 0.5, -0.6])[:d]
    w_b = w_a.copy()
    w_b[:2] = -w_b[:2]
    features = [f"x{i + 1}" for i in range(d)]
    change = n_batches // 2

    def draw(n: int, w: np.ndarray, shift: float = 0.0, prior: Optional[float] = None) -> pd.DataFrame:
        rows_x, rows_y = [], []
        need = n
        while need > 0:
            x = rng.normal(0.0, 1.0, size=(max(need * 3, 64), d))
            x[:, :2] += shift
            score = x @ w + rng.normal(0.0, 0.5, size=x.shape[0])
            y = (score > 0).astype(int)
            flip = rng.random(y.shape[0]) < label_noise
            y = np.where(flip, 1 - y, y)
            if prior is not None:   # rejection-sample to the requested positive-class share
                pos, neg = np.where(y == 1)[0], np.where(y == 0)[0]
                n_pos = int(round(need * prior))
                take = np.concatenate([pos[:n_pos], neg[:need - n_pos]])
                if len(take) < need:
                    continue
                x, y = x[take], y[take]
            rows_x.append(x[:need])
            rows_y.append(y[:need])
            need -= len(rows_y[-1])
        out = pd.DataFrame(np.vstack(rows_x), columns=features)
        out["y"] = np.concatenate(rows_y)
        return out

    def batch(t: int) -> pd.DataFrame:
        if scenario == "S1_STABLE":
            return draw(batch_rows, w_a)
        if scenario == "S2_COVARIATE":
            return draw(batch_rows, w_a, shift=1.0 if t >= change else 0.0)
        if scenario == "S3_PRIOR":
            return draw(batch_rows, w_a, prior=0.80 if t >= change else None)
        if scenario == "S4_CONCEPT":
            return draw(batch_rows, w_b if t >= change else w_a)
        if scenario == "S5_RECURRING":
            third = n_batches // 3
            return draw(batch_rows, w_b if third <= t < 2 * third else w_a)
        if scenario == "S6_TRANSIENT":
            return draw(batch_rows, w_b if change <= t < change + 2 else w_a)
        if scenario == "S7_GRADUAL":
            lo, hi = n_batches // 4, 3 * n_batches // 4
            mix = min(1.0, max(0.0, (t - lo) / (hi - lo)))
            return draw(batch_rows, (1 - mix) * w_a + mix * w_b)
        raise ValueError(scenario)

    points = {
        "S1_STABLE": [], "S2_COVARIATE": [change], "S3_PRIOR": [change], "S4_CONCEPT": [change],
        "S5_RECURRING": [n_batches // 3, 2 * (n_batches // 3)], "S6_TRANSIENT": [change, change + 2],
        "S7_GRADUAL": [n_batches // 4],
    }[scenario]
    return Stream(scenario, features, draw(initial_rows, w_a), [batch(t) for t in range(n_batches)], drift_points=points,
                  notes=f"synthetic d={d}; {n_batches} batches of {batch_rows}; initial {initial_rows}; noise {label_noise}")


# ----------------------------------------------------------------------------
# Models
# ----------------------------------------------------------------------------
def make_model(kind: str, seed: int) -> Pipeline:
    """Same estimator settings as the platform's AutoML models (agents/automl_tools.py); SGD for UPDATE."""
    if kind == "rf":
        clf = RandomForestClassifier(n_estimators=100, min_samples_leaf=2, random_state=seed, n_jobs=1)
    elif kind == "gb":
        clf = GradientBoostingClassifier(n_estimators=100, max_depth=4, random_state=seed)
    elif kind == "lr":
        clf = LogisticRegression(max_iter=1000, random_state=seed)
    elif kind == "dt":
        clf = DecisionTreeClassifier(max_depth=8, random_state=seed)
    elif kind == "sgd":
        clf = SGDClassifier(loss="log_loss", alpha=1e-4, random_state=seed)
    else:
        raise ValueError(kind)
    return Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler()), ("clf", clf)])


MODEL_TYPE = {"rf": "RandomForestClassifier", "gb": "GradientBoostingClassifier", "lr": "LogisticRegression",
              "dt": "DecisionTreeClassifier", "sgd": "SGDClassifier"}


@dataclass
class Deployed:
    """A champion: the model, the data it was trained on (its drift reference) and its holdout macro-F1 baseline."""
    version: str
    model: Pipeline
    reference: pd.DataFrame
    baseline_f1: float
    created_batch: int


def macro_f1(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(f1_score(y_true, y_pred, average="macro", zero_division=0))


def fit_on_window(kind: str, seed: int, window: pd.DataFrame, features: List[str], target: str
                  ) -> Tuple[Optional[Pipeline], Optional[pd.DataFrame], Optional[pd.DataFrame]]:
    """U13: train on the labelled batch (80%, stratified), keep 20% as the gate holdout. None if not trainable."""
    y = window[target].to_numpy()
    if len(np.unique(y)) < 2 or np.unique(y, return_counts=True)[1].min() < 2:
        return None, None, None
    train, hold = train_test_split(window, test_size=HOLDOUT_FRACTION, stratify=y, random_state=seed)
    model = make_model(kind, seed)
    model.fit(train[features], train[target])
    return model, train.reset_index(drop=True), hold.reset_index(drop=True)


# ----------------------------------------------------------------------------
# Evidence z_t (as the platform builds it)
# ----------------------------------------------------------------------------
def distance(ref: pd.DataFrame, cur: pd.DataFrame, features: List[str]) -> float:
    d = monitoring_service.compute_distribution_distance(ref, cur, features, WEIGHTS)
    return float(d) if d is not None else 0.0


def thresholds(n_ref: int, n_cur: int) -> Tuple[float, float]:
    c = calibrated_severity_thresholds(n_ref, n_cur, weights=WEIGHTS)
    return float(c["theta_1"]), float(c["theta_2"])


def build_state(champ: Deployed, archive: List[Deployed], batch: pd.DataFrame, stream: Stream, kind: str,
                preds: np.ndarray, with_history: bool) -> Tuple[DecisionState, Dict[str, Any]]:
    f, y = stream.features, batch[stream.target].to_numpy()
    d_t = distance(champ.reference, batch, f)
    th1, th2 = thresholds(len(champ.reference), len(batch))
    category = "low" if d_t < th1 else ("moderate" if d_t < th2 else "high")
    f1_t = macro_f1(y, preds)
    deg = champ.baseline_f1 - f1_t                      # U5: absolute degradation
    deg_q = tuple(bootstrap_degradation(y, preds, champ.baseline_f1)["quantiles"])

    history: List[HistoricalCandidate] = []
    if with_history:
        for k in archive:
            pk = k.model.predict(batch[f])
            dk = distance(k.reference, batch, f)
            history.append(HistoricalCandidate(
                model_version_id=k.version,
                regime_distance=round(dk, 6),
                regime_threshold=thresholds(len(k.reference), len(batch))[0],
                schema_compatible=True,
                artifacts_loadable=True,
                measured_macro_f1=round(macro_f1(y, pk), 6),
                absolute_gain=round(macro_f1(y, pk) - f1_t, 6),
                created_at=f"{k.created_batch:06d}",
                gain_quantiles=tuple(bootstrap_gain(y, pk, preds)["quantiles"]),
            ))

    state = DecisionState(
        drift_score=round(d_t, 6),
        severity_category=category,
        sample_count=len(batch),
        max_missingness_delta=0.0,
        labels_available=True,
        labelled_count=len(batch),
        labelled_class_count=int(len(np.unique(y))),
        champion_degradation=round(deg, 6),
        champion_model_type=MODEL_TYPE[kind],
        historical_candidates=tuple(history),
        degradation_quantiles=deg_q,
    )
    evidence = {"drift_score": round(d_t, 6), "theta_1": round(th1, 6), "theta_2": round(th2, 6),
                "severity": category, "degradation": round(deg, 6), "archive_size": len(archive)}
    return state, evidence


# ----------------------------------------------------------------------------
# Variants and execution
# ----------------------------------------------------------------------------
def choose(variant: str, state: DecisionState, t: int, cfg: PolicyConfig) -> str:
    if variant in ("A0", "A1", "A2", "B0", "B2"):
        return evaluate_variant(state, variant, cfg).selected_action
    if variant == "A0NG" or variant in SENSITIVITY:
        return evaluate_variant(state, "A0", cfg).selected_action
    if variant == "B1":     # periodic retraining every P batches, regardless of evidence
        return "RETRAIN" if (t + 1) % PERIOD_B1 == 0 else "SKIP"
    if variant == "B3":     # incremental update on every batch
        return "UPDATE"
    raise ValueError(variant)


def gate(y_true: np.ndarray, y_cand: np.ndarray, y_inc: np.ndarray) -> Tuple[bool, str]:
    res = MultiMetricEvaluationPolicy(MultiMetricPolicyConfig()).evaluate(y_true, y_cand, y_inc)
    return bool(res.passed), str(res.terminal_outcome)


def run_stream(stream: Stream, variant: str, kind: str, seed: int, cfg: PolicyConfig) -> Dict[str, Any]:
    measured = cfg                          # costs are reported with the measured values
    cfg = decision_config(cfg, variant)     # decisions use the variant's assumptions
    f, tgt = stream.features, stream.target
    t0 = time.perf_counter()
    model, train, hold = fit_on_window(kind, seed, stream.initial, f, tgt)
    assert model is not None, "initial window must contain both classes"
    champ = Deployed("v0", model, train, macro_f1(hold[tgt].to_numpy(), model.predict(hold[f])), -1)
    archive: List[Deployed] = []
    fit_seconds = time.perf_counter() - t0
    gated = variant in GATED
    cost_cfg = measured.for_estimator(MODEL_TYPE[kind])   # measured costs of this learner (U14), for every variant
    with_history = variant in ("A0", "A2", "A0NG") or variant in SENSITIVITY
    records: List[Dict[str, Any]] = []
    next_version = 1

    for t, batch in enumerate(stream.batches):
        y = batch[tgt].to_numpy()
        preds = champ.model.predict(batch[f])          # test before train: prequential score of the deployed model
        rec: Dict[str, Any] = {"t": t, "version": champ.version, "macro_f1": round(macro_f1(y, preds), 6),
                               "accuracy": round(float(accuracy_score(y, preds)), 6)}
        state, evidence = build_state(champ, archive, batch, stream, kind, preds, with_history)
        rec.update(evidence)
        action = choose(variant, state, t, cfg)
        rec["action"] = action
        outcome, cost = "none", 0.0

        if action in ("RETRAIN", "UPDATE"):
            ts = time.perf_counter()
            if action == "RETRAIN":
                cand, train, hold = fit_on_window(kind, seed, batch, f, tgt)
            else:
                cand, train, hold = None, None, None
                y_b = y
                if len(np.unique(y_b)) >= 2 and np.unique(y_b, return_counts=True)[1].min() >= 2 and hasattr(champ.model[-1], "partial_fit"):
                    train, hold = train_test_split(batch, test_size=HOLDOUT_FRACTION, stratify=y_b, random_state=seed)
                    train, hold = train.reset_index(drop=True), hold.reset_index(drop=True)
                    cand = copy.deepcopy(champ.model)
                    xs = cand[:-1].transform(train[f])          # the scaler stays as fitted; only the weights move
                    cand[-1].partial_fit(xs, train[tgt].to_numpy(), classes=np.array([0, 1]))
            fit_seconds += time.perf_counter() - ts
            cost = cost_cfg.cost(action)
            if cand is None:
                outcome = "infeasible"
            else:
                y_h = hold[tgt].to_numpy()
                p_cand, p_inc = cand.predict(hold[f]), champ.model.predict(hold[f])
                passed, terminal = gate(y_h, p_cand, p_inc) if gated else (True, "UNGATED")
                outcome = "promoted" if passed else f"rejected:{terminal}"
                if passed:
                    archive.append(champ)
                    champ = Deployed(f"v{next_version}", cand, train, macro_f1(y_h, p_cand), t)
                    next_version += 1
        elif action == "REUSE":
            cost = cost_cfg.cost("REUSE")
            chosen = evaluate_variant(state, "A0" if (variant == "A0NG" or variant in SENSITIVITY) else variant, cfg).selected_model_version_id
            hist = next((k for k in archive if k.version == chosen), None)
            if hist is None:
                outcome = "missing"
            else:
                passed, terminal = (gate(y, hist.model.predict(batch[f]), preds) if gated   # on the labelled triggering batch
                                    else (True, "UNGATED"))
                outcome = "promoted" if passed else f"rejected:{terminal}"
                if passed:
                    archive = [k for k in archive if k.version != hist.version] + [champ]
                    champ = hist
        rec["outcome"] = outcome
        rec["cost"] = cost
        records.append(rec)

    f1s = np.array([r["macro_f1"] for r in records])
    acts = [r["action"] for r in records]
    outs = [r["outcome"] for r in records]
    return {
        "stream": stream.name, "variant": variant, "model": kind, "seed": seed,
        "mean_macro_f1": round(float(f1s.mean()), 6),
        "mean_accuracy": round(float(np.mean([r["accuracy"] for r in records])), 6),
        "actions": {a: acts.count(a) for a in ("SKIP", "REUSE", "UPDATE", "RETRAIN")},
        "promotions": outs.count("promoted"),
        "gate_rejections": sum(o.startswith("rejected") for o in outs),
        "total_cost": round(float(sum(r["cost"] for r in records)), 4),
        "fit_seconds": round(fit_seconds, 3),
        "n_batches": len(records),
        "drift_points": stream.drift_points,
        "batches": records,
    }


# ----------------------------------------------------------------------------
# Driver
# ----------------------------------------------------------------------------
def variants_for(kind: str) -> Tuple[str, ...]:
    base = ("A0", "A1", "A2", "B0", "B1", "B2")
    return base + ("B3",) if kind == "sgd" else base


def _job(args: Tuple[str, str, str, int, str]) -> Dict[str, Any]:
    stream_name, variant, kind, seed, elec2_csv = args
    stream = elec2_stream(Path(elec2_csv)) if stream_name == "ELEC2" else synthetic_stream(stream_name, seed)
    return run_stream(stream, variant, kind, seed, load_policy_config(POLICY_CONFIG))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--streams", nargs="+", default=["ELEC2", *SCENARIOS])
    ap.add_argument("--models", nargs="+", default=["rf", "sgd"])
    ap.add_argument("--seeds", nargs="+", type=int, default=list(SEEDS))
    ap.add_argument("--elec2", default=str(ROOT / "data/external/elec2/electricity-normalized.csv"))
    ap.add_argument("--out", default=str(ROOT / "experiments/results"))
    ap.add_argument("--variants", nargs="+", default=None, help="override the variant list (e.g. A0NG)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = ap.parse_args()

    jobs = [(s, v, m, seed, a.elec2) for s in a.streams for m in a.models for v in (a.variants or variants_for(m))
            for seed in a.seeds]
    out = Path(a.out) / time.strftime("run_%Y%m%d_%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    cfg = load_policy_config(POLICY_CONFIG)
    (out / "manifest.json").write_text(json.dumps({
        "protocol": "protocol_v1_1.yaml", "policy_version": cfg.version, "policy_config": cfg.__dict__,
        "gate": MultiMetricPolicyConfig().__dict__, "gate_hash": MultiMetricPolicyConfig().content_hash(),
        "seeds": a.seeds, "streams": a.streams, "models": a.models, "weights": WEIGHTS,
        "holdout_fraction": HOLDOUT_FRACTION, "period_b1": PERIOD_B1,
        "python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__, "sklearn": sklearn.__version__,
        "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "jobs": len(jobs),
    }, indent=2, default=str))

    print(f"{len(jobs)} runs -> {out}", flush=True)
    started = time.perf_counter()
    results: List[Dict[str, Any]] = []
    if a.workers > 1:
        from concurrent.futures import ProcessPoolExecutor, as_completed
        with ProcessPoolExecutor(a.workers) as pool:
            futures = {pool.submit(_job, j): j for j in jobs}
            for i, fut in enumerate(as_completed(futures), 1):
                r = fut.result()
                results.append(r)
                print(f"[{i}/{len(jobs)}] {r['stream']} {r['model']} {r['variant']} seed={r['seed']} "
                      f"F1={r['mean_macro_f1']:.4f} cost={r['total_cost']}", flush=True)
    else:
        for i, j in enumerate(jobs, 1):
            r = _job(j)
            results.append(r)
            print(f"[{i}/{len(jobs)}] {r['stream']} {r['model']} {r['variant']} seed={r['seed']} "
                  f"F1={r['mean_macro_f1']:.4f} cost={r['total_cost']}", flush=True)

    with open(out / "runs.jsonl", "w") as fh:
        for r in sorted(results, key=lambda r: (r["stream"], r["model"], r["variant"], r["seed"])):
            fh.write(json.dumps(r) + "\n")
    print(f"done in {time.perf_counter() - started:.0f}s -> {out / 'runs.jsonl'}", flush=True)


if __name__ == "__main__":
    main()
