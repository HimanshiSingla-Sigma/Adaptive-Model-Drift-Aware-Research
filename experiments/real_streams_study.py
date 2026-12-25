"""AMDA v1.3 against drift detectors and online learners on six real streams (rules: protocol_v1_1.yaml, U18).

  pip install -r experiments/requirements.txt
  python experiments/real_streams_study.py download    fetch the public datasets and verify their checksums
  python experiments/real_streams_study.py run         all runs (resumes: finished runs are kept)
  python experiments/real_streams_study.py report      tables from the stored runs

Results: experiments/results/real_streams_v1/{runs.jsonl,summary.csv,paired.csv,gate_reasons.csv}
"""

from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_v, "1")          # one thread per process, so CPU seconds are comparable
sys.path.insert(0, str(Path(__file__).resolve().parent))
import benefit_gate_study as S  # noqa: E402
import amda_experiments as E  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from river import drift, ensemble, forest, tree  # noqa: E402
from scipy.stats import t as student_t  # noqa: E402

DATA = E.ROOT / "data/external"
OUT = E.ROOT / "experiments/results/real_streams_v1"
GDRIVE = "https://drive.google.com/uc?export=download&confirm=t&id="
FILES = {   # path -> (url, md5)
    "airlines/airlines.arff": ("https://openml.org/data/v1/download/66526/airlines.arff", "2c1189a18602a2cfdfe952b7d262562b"),
    "weather/weather.csv": ("https://raw.githubusercontent.com/scikit-multiflow/streaming-datasets/master/weather.csv",
                            "923b0061d576dfb7ae5b3b0af113e227"),
    "insects/abrupt_balanced.csv": (GDRIVE + "1WQoIuuVgiuXfzv4kvao6XuLQG37V923O", "7e8948db27dbe925df0f8e514f494b2f"),
    "insects/gradual_balanced.csv": (GDRIVE + "1fepYkDxwMbuoRUaG_fsymSzkuapS4vJp", "ff4649ad4c536cc3100266e3f595f9ed"),
    "insects/incremental_reoccurring_balanced.csv": (GDRIVE + "1mSKTSsxzYMjdV005AJqrcMGajuu7dUfW", "fd181481fd18165613c2acded5e7b9f1"),
}
REAL = {   # stream -> (file, initial rows, batch rows)
    "WEATHER": ("weather/weather.csv", 1460, 365),
    "AIRLINES": ("airlines/airlines.arff", 5000, 4000),
    "INSECTS_ABRUPT": ("insects/abrupt_balanced.csv", 2000, 500),
    "INSECTS_GRADUAL": ("insects/gradual_balanced.csv", 2000, 500),
    "INSECTS_RECURRING": ("insects/incremental_reoccurring_balanced.csv", 2000, 500),
}
REAL_ALL = ("ELEC2", *REAL)
SEEDS = (4001, 4002, 4003, 4004, 4005)
NEW = "AMDA_v1.3"
POLICIES = {NEW: ("AMDA", "m3_g98", "G2"), "AMDA_v1.2": ("AMDA", "off", "G1"), "B0": ("B0", "-", "G0"), "B1": ("B1", "-", "G0"),
            "B2": ("B2", "-", "G0"), "B3": ("B3", "-", "G0"), "B4": ("B4", "-", "G0"), "B4G": ("B4G", "-", "G2")}
DETECTORS = ("ADWIN", "DDM", "EDDM", "PH")
ONLINE: Dict[str, Callable[[int], Any]] = {
    "ARF": lambda seed: forest.ARFClassifier(seed=seed),
    "HAT": lambda seed: tree.HoeffdingAdaptiveTreeClassifier(seed=seed),
    "LB": lambda seed: ensemble.LeveragingBaggingClassifier(model=tree.HoeffdingTreeClassifier(), seed=seed),
}


def download() -> None:
    for name, (url, md5) in FILES.items():
        path = DATA / name
        for _ in range(5):
            if path.exists() and hashlib.md5(path.read_bytes()).hexdigest() == md5:
                print("ok", name)
                break
            path.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(url, timeout=300) as r:
                path.write_bytes(r.read())
        else:
            raise SystemExit(f"{name}: checksum mismatch after 5 attempts")


def read_airlines(path: Path) -> pd.DataFrame:
    """ARFF with nominal columns, coded by the position of each value in its declared list."""
    names, codes = [], {}
    with open(path) as fh:
        for skip, line in enumerate(fh, 1):
            if line.lower().startswith("@data"):
                break
            m = re.match(r"@attribute\s+(\S+)\s+(.*)", line, re.I)
            if m:
                names.append(m[1])
                if m[2].startswith("{"):
                    values = [v.strip().strip("'") for v in m[2].strip()[1:-1].split(",")]
                    codes[m[1]] = {v: i for i, v in enumerate(values)}
    df = pd.read_csv(path, skiprows=skip, header=None, names=names, skipinitialspace=True, dtype=str)
    for c in names:
        text = df[c].str.strip().str.strip("'")
        df[c] = text.map(codes[c]) if c in codes else pd.to_numeric(text)
    if df.isna().any().any():
        raise ValueError("unparsed values in airlines.arff")
    return df


@lru_cache(maxsize=1)
def real_stream(name: str) -> E.Stream:
    file, initial, size = REAL[name]
    df = read_airlines(DATA / file) if name == "AIRLINES" else pd.read_csv(DATA / file, header=0 if name == "WEATHER" else None)
    features = [f"x{i + 1}" for i in range(df.shape[1] - 1)]
    df.columns = [*features, "y"]
    df["y"] = np.unique(df["y"], return_inverse=True)[1]
    rest = df.iloc[initial:]
    batches = [rest.iloc[i:i + size].reset_index(drop=True) for i in range(0, len(rest) - size + 1, size)]
    return E.Stream(name, features, df.iloc[:initial].reset_index(drop=True), batches)


def stream_for(name: str, seed: int) -> E.Stream:
    if name in REAL:
        return real_stream(name)
    return E.elec2_stream(S.ELEC2) if name == "ELEC2" else E.synthetic_stream(name, seed)


def make_alarm(name: str) -> Callable[[np.ndarray], bool]:
    """Feeds a batch of errors to the detector; True (and a fresh detector) if it signals a rise of the error."""
    new = {"ADWIN": drift.ADWIN, "DDM": drift.binary.DDM, "EDDM": drift.binary.EDDM,
           "PH": lambda: drift.PageHinkley(mode="up")}[name]
    current = [new()]

    def alarm(errors: np.ndarray) -> bool:
        d, fired = current[0], False
        for e in errors:
            before = d.estimation if name == "ADWIN" else 0.0
            d.update(int(e))
            if d.drift_detected and (name != "ADWIN" or d.estimation > before):
                fired = True
                break
        if fired:
            current[0] = new()
        return fired

    return alarm


def run_online(stream: E.Stream, name: str, seed: int) -> List[float]:
    model, f = ONLINE[name](seed), stream.features

    def learn(df: pd.DataFrame) -> None:
        for x, y in zip(df[f].to_dict("records"), df[stream.target].tolist()):
            model.learn_one(x, y)

    learn(stream.initial)
    scores = []
    for batch in stream.batches:
        preds = [model.predict_one(x) for x in batch[f].to_dict("records")]
        preds = np.array([0 if p is None else p for p in preds])
        scores.append(E.macro_f1(batch[stream.target].to_numpy(), preds))
        learn(batch)
    return scores


Job = Tuple[str, str, str, int]   # stream, learner, method, seed


def job(args: Job) -> Dict[str, Any]:
    name, kind, method, seed = args
    stream = stream_for(name, seed)
    out: Dict[str, Any] = {"stream": name, "model": kind, "method": method, "seed": seed}
    t0 = time.process_time()
    if method in ONLINE:
        out["batch_f1"] = [round(v, 6) for v in run_online(stream, method, seed)]
    else:
        spec = POLICIES.get(method, (method, "-", "G0"))
        res = S.run(stream, kind, seed, *spec, alarm=make_alarm(method) if method in DETECTORS else None)
        rows = res["rows"]
        out["batch_f1"] = [round(r["f1"], 6) for r in rows]
        out["cost"] = round(sum(r["cost"] for r in rows), 4)
        out["actions"] = {a: sum(r["action"] == a for r in rows) for a in ("SKIP", "REUSE", "UPDATE", "RETRAIN")}
        out["executions"] = res["executions"]
    out["cpu_seconds"] = round(time.process_time() - t0, 3)
    out["f1"] = round(float(np.mean(out["batch_f1"])), 6)
    if "cost" in out:
        out["score"] = round(out["f1"] - S.ETA * out["cost"] / len(out["batch_f1"]), 6)
    return out


def all_jobs() -> List[Job]:
    jobs = []
    for s in (*REAL_ALL, *E.SCENARIOS):
        for seed in SEEDS:
            jobs += [(s, k, m, seed) for k in S.MODELS for m in (*POLICIES, *DETECTORS) if not (m == "B3" and k != "sgd")]
            jobs += [(s, "online", m, seed) for m in ONLINE]
    weight = {"AIRLINES": 0, "INSECTS_RECURRING": 1, "INSECTS_ABRUPT": 2, "ELEC2": 3}
    return sorted(jobs, key=lambda j: (weight.get(j[0], 9), j[1] != "rf"))


def load() -> List[Dict[str, Any]]:
    path = OUT / "runs.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def run_all(workers: int) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    done = {(r["stream"], r["model"], r["method"], r["seed"]) for r in load()}
    todo = [j for j in all_jobs() if j not in done]
    print(f"{len(done)} done, {len(todo)} to run", flush=True)
    t0, step = time.perf_counter(), max(1, len(todo) // 20)
    failed = []
    with ProcessPoolExecutor(workers) as pool, open(OUT / "runs.jsonl", "a") as fh:
        futures = {pool.submit(job, j): j for j in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            if fut.exception():
                failed.append((futures[fut], repr(fut.exception())))
                print("FAILED", *failed[-1], flush=True)
            else:
                fh.write(json.dumps(fut.result()) + "\n")
                fh.flush()
            if i % step == 0 or i == len(todo):
                print(f"{i}/{len(todo)} after {time.perf_counter() - t0:.0f}s", flush=True)
    if failed:
        raise SystemExit(f"{len(failed)} runs failed; run again after fixing them")


def report() -> None:
    df = pd.DataFrame(load())
    summary = df.groupby(["stream", "model", "method"])[["f1", "cost", "score", "cpu_seconds"]].mean().round(4)
    summary.to_csv(OUT / "summary.csv")
    paired = []
    for (stream, kind), g in df[df.model != "online"].groupby(["stream", "model"]):
        others = pd.concat([g, df[(df.stream == stream) & (df.model == "online")]])
        ours = g[g.method == NEW].set_index("seed")
        for method, o in others[others.method != NEW].groupby("method"):
            o = o.set_index("seed")
            row = {"stream": stream, "model": kind, "versus": method, "n": len(o)}
            for m in ("f1", "score"):
                d = (ours[m] - o[m]).dropna()
                if len(d) > 1:
                    half = student_t.ppf(0.975, len(d) - 1) * d.std(ddof=1) / len(d) ** 0.5
                    row.update({f"d_{m}": d.mean(), f"d_{m}_low": d.mean() - half, f"d_{m}_high": d.mean() + half})
            paired.append(row)
    pd.DataFrame(paired).round(4).to_csv(OUT / "paired.csv", index=False)
    # Why candidates were (not) promoted, and how often they beat the old champion on the next batch
    ex = pd.DataFrame([{"stream": r["stream"], "model": r["model"], "method": r["method"], **e}
                       for r in load() if r["method"] in (NEW, "AMDA_v1.2", "B4G") for e in r["executions"]])
    ex["scored"], ex["helped"] = ex["next_gain"].notna(), ex["next_gain"] > 0
    ex.groupby(["stream", "model", "method", "reason"]).agg(n=("t", "size"), scored=("scored", "sum"),
                                                            helped=("helped", "sum")).to_csv(OUT / "gate_reasons.csv")
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    real = summary.reset_index()
    real = real[real.stream.isin(REAL_ALL)]
    for kind in S.MODELS:
        for m in ("score", "f1"):
            part = real[(real.model == kind) | ((real.model == "online") & (m == "f1"))]
            table = part.pivot(index="method", columns="stream", values=m)[list(REAL_ALL)]
            table["mean"] = table.mean(axis=1)
            table["avg_rank"] = table[list(REAL_ALL)].rank(ascending=False).mean(axis=1)
            table["AMDA wins"] = (table[list(REAL_ALL)].lt(table.loc[NEW, list(REAL_ALL)])).sum(axis=1)
            print(f"\n=== {kind}: {m} ===\n{table.sort_values('avg_rank').round(4).to_string()}")
    print("\n=== CPU seconds per run ===")
    print(real.pivot_table(index=["model", "method"], columns="stream", values="cpu_seconds")[list(REAL_ALL)].round(1).to_string())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("phase", choices=("download", "run", "report"))
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = ap.parse_args()
    {"download": download, "run": lambda: run_all(a.workers), "report": report}[a.phase]()
