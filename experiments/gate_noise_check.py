"""How often does the first-champion gate admit a model? (evidence for protocol amendment U15)

For 40 datasets each of pure noise, a weak pattern and a clear pattern (300 rows, 2 features, Decision Tree), runs the
platform's own preprocessing, split, tuning and both gates: the old majority-class baseline (bootstrap_majority_v1,
reproduced here) and the chance baseline now in the platform (bootstrap_chance_v1).

Usage: python experiments/gate_noise_check.py   -> experiments/results/gate_u15/noise_check.json
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ["AMDA_PERSISTENCE_MODE"] = "memory"
os.environ["AMDA_STORAGE_BACKEND"] = "local"
os.environ["MLFLOW_TRACKING_URI"] = ""

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from amda.agents.automl_tools import (  # noqa: E402
    build_estimator, preprocess_features_tool, transform_and_split_tool, tune_hyperparameters_tool,
)
from amda.services.candidate_evaluation_policy import (  # noqa: E402
    compute_paired_bootstrap_ci, evaluate_bootstrap_gate,
)

N_DATASETS, ROWS = 40, 300
KINDS = {"pure_noise": 0.0, "weak_pattern": 0.5, "clear_pattern": 1.5}


def dataset(seed: int, strength: float) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    x1, x2 = rng.normal(0, 1, ROWS), rng.normal(0, 1, ROWS)
    y = (strength * x1 + rng.normal(0, 1, ROWS) > 0).astype(int) if strength > 0 else rng.integers(0, 2, ROWS)
    return pd.DataFrame({"x1": x1, "x2": x2, "label": y})


def majority_gate(y_true: np.ndarray, y_pred: np.ndarray, majority: int) -> bool:
    """The replaced gate (bootstrap_majority_v1): CI lower bound of macroF1(model) - macroF1(always majority) > 0."""
    ci_lower, _, _ = compute_paired_bootstrap_ci(y_true=y_true, y_cand=y_pred, y_incumb=np.full_like(y_true, majority),
                                                 classes=np.unique(y_true), b_replicates=1000, confidence_level=0.95, seed=42)
    return bool(ci_lower > 0.0)


def main() -> None:
    out = {"datasets_per_kind": N_DATASETS, "rows": ROWS, "model": "decision_tree", "results": {}}
    for kind, strength in KINDS.items():
        counts = {"majority_default": 0, "majority_tuned": 0, "chance_default": 0, "chance_tuned": 0}
        for seed in range(100, 100 + N_DATASETS):
            X, y, f, _, _ = preprocess_features_tool(df=dataset(seed, strength), target_col="label", scaling="standard", step_index=2)
            Xtr, ytr, _, _, Xte, yte, _, log = transform_and_split_tool(
                X=X, y=y, feature_names=f, test_size=0.2, val_size=0.1, seed=42, scaling="standard",
                missing_strategy="median", project_name="gate_check", step_index=3)
            ytr, yte = np.asarray(ytr).astype(int), np.asarray(yte).astype(int)
            majority, prior = int(np.bincount(ytr).argmax()), np.bincount(ytr) / len(ytr)
            for tuned in (False, True):
                params = tune_hyperparameters_tool(log.details["X_train_raw"], ytr, f, "decision_tree", seed=42)[0] if tuned else {}
                model, _ = build_estimator("decision_tree", 42, params)
                model.fit(Xtr, ytr)
                pred = model.predict(Xte)
                tag = "tuned" if tuned else "default"
                counts[f"majority_{tag}"] += majority_gate(yte, pred, majority)
                counts[f"chance_{tag}"] += bool(evaluate_bootstrap_gate(yte, pred, majority, class_prior=prior)["passed"])
        out["results"][kind] = {k: {"passed": v, "share": round(v / N_DATASETS, 4)} for k, v in counts.items()}
        print(kind, {k: f"{v}/{N_DATASETS}" for k, v in counts.items()}, flush=True)
    dest = ROOT / "experiments/results/gate_u15"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "noise_check.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
