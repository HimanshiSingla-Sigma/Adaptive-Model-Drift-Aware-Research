"""Tables, statistics and figures from an AMDA experiment run (experiments/amda_experiments.py).

Usage: python experiments/analyze_results.py experiments/results/run_<timestamp>
Writes <run>/analysis/: summary.csv, comparisons.csv, recovery.csv, actions.csv, dataset_stats.json, fig_*.png.
Every number comes from runs.jsonl or the dataset; nothing is typed in.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

# Reference categorical palette (dataviz skill, light mode), fixed order; text stays in ink colours
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
INK, INK_2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e4e3df", "#ffffff"
ACTION_COLOURS = {"SKIP": "#c9c8c2", "REUSE": SERIES[2], "UPDATE": SERIES[3], "RETRAIN": SERIES[0]}
VARIANT_NAMES = {
    "A0": "A0 AMDA (full)", "A1": "A1 no REUSE", "A2": "A2 no cost", "B0": "B0 static",
    "B1": "B1 periodic", "B2": "B2 drift-triggered", "B3": "B3 always update", "A0NG": "A0 without gate",
    "A0_RC05": "A0, relative costs x0.5", "A0_RC2": "A0, relative costs x2", "A0_L025": "A0, lambda 0.25", "A0_L1": "A0, lambda 1.0",
}

plt.rcParams.update({
    "figure.dpi": 150, "savefig.dpi": 300, "font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9,
    "axes.edgecolor": INK_2, "axes.labelcolor": INK, "xtick.color": INK_2, "ytick.color": INK_2,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.spines.top": False,
    "axes.spines.right": False, "legend.frameon": False, "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
    "lines.linewidth": 1.6,
})


def load(run_dir: Path) -> List[Dict]:
    with open(run_dir / "runs.jsonl") as fh:
        return [json.loads(line) for line in fh]


def summary_table(runs: List[Dict]) -> pd.DataFrame:
    rows = []
    for r in runs:
        rows.append({
            "stream": r["stream"], "model": r["model"], "variant": r["variant"], "seed": r["seed"],
            "macro_f1": r["mean_macro_f1"], "accuracy": r["mean_accuracy"], "cost": r["total_cost"],
            "retrain": r["actions"]["RETRAIN"], "update": r["actions"]["UPDATE"], "reuse": r["actions"]["REUSE"],
            "skip": r["actions"]["SKIP"], "promotions": r["promotions"], "gate_rejections": r["gate_rejections"],
            "fit_seconds": r["fit_seconds"], "n_batches": r["n_batches"],
        })
    df = pd.DataFrame(rows)
    agg = df.groupby(["stream", "model", "variant"]).agg(
        seeds=("seed", "count"),
        macro_f1_mean=("macro_f1", "mean"), macro_f1_sd=("macro_f1", "std"),
        accuracy_mean=("accuracy", "mean"), accuracy_sd=("accuracy", "std"),
        cost_mean=("cost", "mean"), cost_sd=("cost", "std"),
        retrain_mean=("retrain", "mean"), update_mean=("update", "mean"), reuse_mean=("reuse", "mean"),
        skip_mean=("skip", "mean"), promotions_mean=("promotions", "mean"),
        gate_rejections_mean=("gate_rejections", "mean"), fit_seconds_mean=("fit_seconds", "mean"),
        n_batches=("n_batches", "first"),
    ).reset_index()
    return agg.round(4)


def comparisons(runs: List[Dict]) -> pd.DataFrame:
    """A0 against every other variant on the same stream, model and seed.
    Seed level: paired difference of mean macro-F1 (n = seeds), 95% t-interval.
    Batch level: Wilcoxon signed-rank on per-batch macro-F1 differences pooled over seeds (descriptive:
    consecutive batches are not independent)."""
    by = {(r["stream"], r["model"], r["variant"], r["seed"]): r for r in runs}
    out = []
    for (stream, model) in sorted({(r["stream"], r["model"]) for r in runs}):
        seeds = sorted({r["seed"] for r in runs if r["stream"] == stream and r["model"] == model})
        variants = sorted({r["variant"] for r in runs if r["stream"] == stream and r["model"] == model})
        for v in variants:
            if v == "A0":
                continue
            d_seed, d_batch, d_cost = [], [], []
            for s in seeds:
                a, b = by.get((stream, model, "A0", s)), by.get((stream, model, v, s))
                if not a or not b:
                    continue
                d_seed.append(a["mean_macro_f1"] - b["mean_macro_f1"])
                d_cost.append(a["total_cost"] - b["total_cost"])
                d_batch += [x["macro_f1"] - y["macro_f1"] for x, y in zip(a["batches"], b["batches"])]
            d_seed, d_batch = np.array(d_seed), np.array(d_batch)
            n = len(d_seed)
            mean = float(d_seed.mean()) if n else float("nan")
            half = float(stats.t.ppf(0.975, n - 1) * d_seed.std(ddof=1) / np.sqrt(n)) if n > 1 else float("nan")
            nz = d_batch[np.abs(d_batch) > 1e-12]
            p = float(stats.wilcoxon(nz).pvalue) if len(nz) >= 10 else float("nan")
            out.append({
                "stream": stream, "model": model, "baseline": v, "seeds": n,
                "delta_f1_A0_minus_baseline": round(mean, 4),
                "ci95_low": round(mean - half, 4), "ci95_high": round(mean + half, 4),
                "delta_cost_A0_minus_baseline": round(float(np.mean(d_cost)), 3) if d_cost else float("nan"),
                "batches_paired": int(len(d_batch)), "batches_A0_better": int((d_batch > 1e-12).sum()),
                "batches_A0_worse": int((d_batch < -1e-12).sum()), "wilcoxon_p_batch": p,
            })
    return pd.DataFrame(out)


def recovery(runs: List[Dict]) -> pd.DataFrame:
    """Batches from the first drift point until macro-F1 is back within 0.05 of the pre-drift mean for 2
    consecutive batches (synthetic scenarios with a drift point). Censored runs report the remaining length."""
    out = []
    for r in runs:
        pts = r["drift_points"]
        if r["stream"] == "ELEC2" or not pts:
            continue
        f1 = np.array([b["macro_f1"] for b in r["batches"]])
        t0 = pts[0]
        target = f1[:t0].mean() - 0.05
        rec, censored = None, False
        for t in range(t0, len(f1) - 1):
            if f1[t] >= target and f1[t + 1] >= target:
                rec = t - t0
                break
        if rec is None:
            rec, censored = len(f1) - t0, True
        out.append({"stream": r["stream"], "model": r["model"], "variant": r["variant"], "seed": r["seed"],
                    "recovery_batches": rec, "censored": censored,
                    "post_drift_f1": round(float(f1[t0:].mean()), 4)})
    df = pd.DataFrame(out)
    if df.empty:
        return df
    return df.groupby(["stream", "model", "variant"]).agg(
        recovery_mean=("recovery_batches", "mean"), recovery_sd=("recovery_batches", "std"),
        censored_runs=("censored", "sum"), post_drift_f1_mean=("post_drift_f1", "mean"),
        post_drift_f1_sd=("post_drift_f1", "std"),
    ).reset_index().round(3)


def sensitivity(runs: List[Dict], summary: pd.DataFrame) -> pd.DataFrame:
    """A0 under perturbed decision assumptions (A0_RC05/A0_RC2: relative costs x0.5/x2; A0_L025/A0_L1: lambda) against
    A0 on the same stream, learner and seed: macro-F1 and cost differences, share of batches with the same action, and
    how often A0's macro-F1 ranking against an adaptive baseline (B1, B2, B3) flips."""
    by = {(r["stream"], r["model"], r["variant"], r["seed"]): r for r in runs}
    rows = []
    for (st, m, v, seed), r in by.items():
        if not v.startswith("A0_") or (st, m, "A0", seed) not in by:
            continue
        a = by[(st, m, "A0", seed)]
        rows.append({"variant": v, "model": m, "stream": st,
                     "d_f1": r["mean_macro_f1"] - a["mean_macro_f1"], "d_cost": r["total_cost"] - a["total_cost"],
                     "agree": float(np.mean([x["action"] == y["action"] for x, y in zip(a["batches"], r["batches"])]))})
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    s = summary.set_index(["stream", "model", "variant"])
    flips = []
    for (v, m), g in df.groupby(["variant", "model"]):
        n_cmp = n_flip = 0
        for st in g.stream.unique():
            for b in ("B1", "B2", "B3"):
                if (st, m, b) not in s.index:
                    continue
                n_cmp += 1
                ref = s.loc[(st, m, "A0"), "macro_f1_mean"] > s.loc[(st, m, b), "macro_f1_mean"]
                n_flip += int((s.loc[(st, m, v), "macro_f1_mean"] > s.loc[(st, m, b), "macro_f1_mean"]) != ref)
        flips.append({"variant": v, "model": m, "ranking_comparisons": n_cmp, "ranking_flips": n_flip})
    out = df.groupby(["variant", "model"]).agg(
        d_f1_mean=("d_f1", "mean"), d_f1_min=("d_f1", "min"), d_f1_max=("d_f1", "max"),
        d_cost_mean=("d_cost", "mean"), agree_mean=("agree", "mean"), agree_min=("agree", "min"),
    ).reset_index().merge(pd.DataFrame(flips), on=["variant", "model"])
    return out.round(4)


# ----------------------------------------------------------------------------
# Figures
# ----------------------------------------------------------------------------
def rolling(x: np.ndarray, k: int) -> np.ndarray:
    if k <= 1:
        return x
    return pd.Series(x).rolling(k, min_periods=1).mean().to_numpy()


def fig_timeseries(runs: List[Dict], stream: str, model: str, variants: List[str], path: Path, seed: int = 42,
                   window: int = 1, title: str = "") -> None:
    fig, (ax, axa) = plt.subplots(2, 1, figsize=(7.0, 3.6), sharex=True, gridspec_kw={"height_ratios": [4, 1]})
    sel = {r["variant"]: r for r in runs if r["stream"] == stream and r["model"] == model and r["seed"] == seed}
    for i, v in enumerate(variants):
        if v not in sel:
            continue
        f1 = np.array([b["macro_f1"] for b in sel[v]["batches"]])
        # B0 dashed and drawn wider underneath, so it stays visible where another baseline never adapts either
        style = dict(linestyle=(0, (4, 2)), linewidth=2.6, zorder=1) if v == "B0" else dict(zorder=3 if v == "A0" else 2)
        ax.plot(np.arange(len(f1)), rolling(f1, window), color=SERIES[i], label=VARIANT_NAMES[v], **style)
    for p in sel.get("A0", {}).get("drift_points", []):
        ax.axvline(p, color=INK_2, linestyle="--", linewidth=0.8)
        axa.axvline(p, color=INK_2, linestyle="--", linewidth=0.8)
    ax.set_ylabel("Prequential macro-F1" + (f" ({window}-batch mean)" if window > 1 else ""))
    ax.legend(loc="lower left", bbox_to_anchor=(0.0, 1.0), ncol=min(4, len(variants)), fontsize=8)
    if title:
        ax.set_title(title, loc="left", color=INK, pad=20)
    # A0 actions underneath (identity by row label as well as colour)
    if "A0" in sel:
        acts = [b["action"] for b in sel["A0"]["batches"]]
        outs = [b["outcome"] for b in sel["A0"]["batches"]]
        rows = ["RETRAIN", "UPDATE", "REUSE"]
        for j, a in enumerate(rows):
            xs = [t for t, x in enumerate(acts) if x == a]
            promoted = [t for t in xs if outs[t] == "promoted"]
            rejected = [t for t in xs if outs[t] != "promoted"]
            axa.scatter(promoted, [j] * len(promoted), s=14, color=ACTION_COLOURS[a], marker="o", zorder=3)
            axa.scatter(rejected, [j] * len(rejected), s=14, facecolors="none", edgecolors=ACTION_COLOURS[a],
                        marker="o", linewidths=0.9, zorder=3)
        axa.set_yticks(range(len(rows)))
        axa.set_yticklabels(rows, fontsize=7)
        axa.set_ylim(-0.6, len(rows) - 0.4)
        axa.grid(axis="y", visible=False)
        axa.set_ylabel("A0", fontsize=8)
    axa.set_xlabel("Monitoring batch")
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


# Label placement for the cost charts, per model (points: offset in points; callouts: text position in data units,
# with a leader line, for variants that sit on top of each other)
LABEL_OFFSETS = {
    "rf": {"A0": (-7, -13, "right"), "A1": (7, -14, "left"), "A2": (6, 8, "left"), "A0NG": (6, 4, "left"),
           "B2": (-7, 7, "right")},
    "sgd": {"B2": (-7, 7, "right")},
}
CALLOUTS = {"sgd": {"A2": (44, 0.700), "A0": (44, 0.688), "A1": (44, 0.676), "B1": (44, 0.664)}}


def fig_f1_vs_cost(summary: pd.DataFrame, stream: str, model: str, path: Path, title: str) -> None:
    s = summary[(summary["stream"] == stream) & (summary["model"] == model)]
    fig, ax = plt.subplots(figsize=(4.6, 3.2))
    for _, row in s.iterrows():
        v, xy = row["variant"], (row["cost_mean"], row["macro_f1_mean"])
        colour = SERIES[0] if v == "A0" else INK_2
        ax.errorbar(*xy, yerr=row["macro_f1_sd"], fmt="o", color=colour, markersize=6, capsize=2, linewidth=1)
        callout = CALLOUTS.get(model, {}).get(v)
        if callout:
            ax.annotate(VARIANT_NAMES[v], xy, xytext=callout, textcoords="data", ha="left", va="center",
                        fontsize=7.5, color=INK, arrowprops=dict(arrowstyle="-", color=INK_2, linewidth=0.6,
                                                                 shrinkA=0, shrinkB=4))
            continue
        dx, dy, ha = LABEL_OFFSETS.get(model, {}).get(v, (6, 4, "left"))
        ax.annotate(VARIANT_NAMES[v], xy, textcoords="offset points", xytext=(dx, dy), ha=ha, fontsize=7.5, color=INK)
    ax.set_xlabel("Total adaptation cost (protocol units)")
    ax.set_ylabel("Mean prequential macro-F1")
    ax.set_title(title, loc="left", color=INK)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def fig_actions(summary: pd.DataFrame, model: str, path: Path, title: str) -> None:
    s = summary[(summary["model"] == model) & (summary["variant"] == "A0")].set_index("stream")
    order = [x for x in ["ELEC2", "S1_STABLE", "S2_COVARIATE", "S3_PRIOR", "S4_CONCEPT", "S5_RECURRING",
                         "S6_TRANSIENT", "S7_GRADUAL"] if x in s.index]
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    left = np.zeros(len(order))
    for a, col in [("SKIP", "skip_mean"), ("REUSE", "reuse_mean"), ("UPDATE", "update_mean"), ("RETRAIN", "retrain_mean")]:
        share = np.array([s.loc[o, col] / s.loc[o, "n_batches"] for o in order])
        ax.barh(order, share, left=left, color=ACTION_COLOURS[a], label=a, edgecolor=SURFACE, linewidth=1.5)
        left += share
    ax.set_xlim(0, 1)
    ax.set_xlabel("Share of monitoring batches (A0, mean over seeds)")
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.legend(ncol=4, loc="lower center", bbox_to_anchor=(0.5, 1.0), fontsize=8)
    ax.set_title(title, loc="left", color=INK, pad=22)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)


def dataset_figures(out: Path) -> Dict:
    """ELEC2 exploratory statistics (Section 5.1): class balance, feature summaries, correlations, drift over time."""
    csv = ROOT / "data/external/elec2/electricity-normalized.csv"
    if not csv.exists():
        return {}
    df = pd.read_csv(csv)
    feats = ["day", "period", "nswprice", "nswdemand", "vicprice", "vicdemand", "transfer"]
    y = (df["class"].astype(str).str.upper() == "UP").astype(int)
    info = {
        "rows": int(len(df)), "columns": list(df.columns), "missing_values": int(df.isna().sum().sum()),
        "duplicate_rows": int(df.duplicated().sum()), "class_counts": df["class"].value_counts().to_dict(),
        "feature_summary": df[feats].describe().round(4).to_dict(),
        "correlation": df[feats].assign(target_up=y).corr().round(3).to_dict(),
    }
    # Correlation heatmap: diverging blue / neutral / orange, fixed range [-1, 1]
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("div", [SERIES[0], "#f1f0ed", SERIES[1]])
    corr = df[feats].assign(target_up=y).corr()
    fig, ax = plt.subplots(figsize=(4.8, 4.0))
    im = ax.imshow(corr.values, cmap=cmap, vmin=-1, vmax=1)
    ax.set_xticks(range(len(corr)))
    ax.set_yticks(range(len(corr)))
    ax.set_xticklabels(corr.columns, rotation=45, ha="right", fontsize=7.5)
    ax.set_yticklabels(corr.columns, fontsize=7.5)
    ax.grid(False)
    for i in range(len(corr)):
        for j in range(len(corr)):
            ax.text(j, i, f"{corr.values[i, j]:.2f}", ha="center", va="center", fontsize=6.5, color=INK)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    ax.set_title("ELEC2 feature correlations (Pearson)", loc="left", color=INK)
    fig.tight_layout()
    fig.savefig(out / "fig_elec2_correlation.png", bbox_inches="tight")
    plt.close(fig)

    # Class share per week: the prior itself drifts over time
    week = np.arange(len(df)) // 336
    share = y.groupby(week).mean()
    fig, ax = plt.subplots(figsize=(6.4, 2.4))
    ax.plot(share.index, share.values, color=SERIES[0])
    ax.axhline(y.mean(), color=INK_2, linestyle="--", linewidth=0.8)
    ax.annotate(f"overall {y.mean():.3f}", (share.index.max(), y.mean()), textcoords="offset points",
                xytext=(-4, 4), ha="right", fontsize=7.5, color=INK_2)
    ax.set_xlabel("Week (336 rows)")
    ax.set_ylabel("Share of UP labels")
    ax.set_title("ELEC2 class prior per week", loc="left", color=INK)
    fig.tight_layout()
    fig.savefig(out / "fig_elec2_class_share.png", bbox_inches="tight")
    plt.close(fig)

    # Feature distributions: first 4 weeks (training window) against the last 4 weeks
    fig, axes = plt.subplots(2, 4, figsize=(7.2, 3.4))
    first, last = df.iloc[:1344], df.iloc[-1344:]
    for ax, f in zip(axes.ravel(), feats):
        bins = np.linspace(df[f].min(), df[f].max(), 30)
        ax.hist(first[f], bins=bins, color=SERIES[0], alpha=0.75, label="first 4 weeks")
        ax.hist(last[f], bins=bins, color=SERIES[1], alpha=0.6, label="last 4 weeks")
        ax.set_title(f, fontsize=8, color=INK)
        ax.tick_params(labelsize=6.5)
        ax.grid(False)
    axes.ravel()[-1].axis("off")
    handles, labels = axes.ravel()[0].get_legend_handles_labels()
    axes.ravel()[-1].legend(handles, labels, loc="center", fontsize=8)
    fig.suptitle("ELEC2 feature distributions: training window vs end of stream", x=0.02, ha="left",
                 fontsize=10, color=INK)
    fig.tight_layout()
    fig.savefig(out / "fig_elec2_feature_distributions.png", bbox_inches="tight")
    plt.close(fig)
    return info


def main() -> None:
    run_dir = Path(sys.argv[1])
    out = run_dir / "analysis"
    out.mkdir(exist_ok=True)
    runs = load(run_dir)

    summary = summary_table(runs)
    summary.to_csv(out / "summary.csv", index=False)
    comparisons(runs).to_csv(out / "comparisons.csv", index=False)
    recovery(runs).to_csv(out / "recovery.csv", index=False)
    sensitivity(runs, summary).to_csv(out / "sensitivity.csv", index=False)
    info = dataset_figures(out)
    (out / "dataset_stats.json").write_text(json.dumps(info, indent=2, default=str))

    models = sorted({r["model"] for r in runs})
    streams = {r["stream"] for r in runs}
    if "ELEC2" in streams:
        fig_timeseries(runs, "ELEC2", "rf", ["A0", "B0", "B1", "B2"], out / "fig_elec2_rf_timeseries.png",
                       window=4, title="ELEC2, Random Forest (seed 42)")
        for m in models:
            fig_f1_vs_cost(summary, "ELEC2", m, out / f"fig_elec2_{m}_f1_vs_cost.png",
                           f"ELEC2, {'Random Forest' if m == 'rf' else 'SGD'}: accuracy vs adaptation cost")
    for sc in ("S4_CONCEPT", "S5_RECURRING", "S2_COVARIATE", "S6_TRANSIENT"):
        if sc in streams:
            fig_timeseries(runs, sc, "rf", ["A0", "B0", "B1", "B2"], out / f"fig_{sc.lower()}_rf_timeseries.png",
                           title=f"{sc.replace('_', ' ')}, Random Forest (seed 42)")
    if "sgd" in models and "S4_CONCEPT" in streams:
        fig_timeseries(runs, "S4_CONCEPT", "sgd", ["A0", "B0", "B3", "B2"], out / "fig_s4_concept_sgd_timeseries.png",
                       title="S4 CONCEPT, SGD (seed 42)")
    for m in models:
        fig_actions(summary, m, out / f"fig_actions_{m}.png",
                    f"Actions chosen by AMDA (A0), {'Random Forest' if m == 'rf' else 'SGD'}")
    print(f"analysis -> {out}")


if __name__ == "__main__":
    main()
