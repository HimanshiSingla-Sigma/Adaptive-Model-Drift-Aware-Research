"""Fig. 1: end-to-end AMDA workflow, as implemented (platform code + policy v1.3), for paper v4.

Every box names something the code does; nothing aspirational. Outputs: fig1_amda_workflow_v4.png, fig4_elec2_f1_vs_cost_v4.png
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

INK, INK_2, LINE = "#0b0b0b", "#52514e", "#3d3c39"
FILL_A, FILL_B = "#f3f2ef", "#eaf1fb"
ENGINE, DECIDE, GATE = "#2a78d6", "#fff4d6", "#e7f6ef"

fig, ax = plt.subplots(figsize=(7.2, 9.4))
ax.set_xlim(0, 100)
ax.set_ylim(0, 130)
ax.axis("off")


def box(x, y, w, h, text, fill="white", edge=LINE, bold=False, size=7.2, color=INK, round_=0.8):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle=f"round,pad=0.2,rounding_size={round_}",
                                facecolor=fill, edgecolor=edge, linewidth=0.9))
    ax.text(x, y, text, ha="center", va="center", fontsize=size, color=color,
            fontweight="bold" if bold else "normal", linespacing=1.25)


def arrow(x1, y1, x2, y2, label=None, lx=0, ly=0, style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style, mutation_scale=9, color=LINE,
                                 linewidth=0.9, linestyle=ls, shrinkA=0, shrinkB=0))
    if label:
        ax.text((x1 + x2) / 2 + lx, (y1 + y2) / 2 + ly, label, fontsize=6.4, color=INK_2, ha="center", va="center",
                fontweight="bold")


def lane(x, y, w, h, title, fill):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3,rounding_size=1.2", facecolor=fill,
                                edgecolor=INK_2, linewidth=0.8))
    ax.text(x + w / 2, y + h - 2.0, title, ha="center", va="center", fontsize=8, color=INK, fontweight="bold")


# ---------------------------------------------------------------- Phase A
lane(1, 2, 26, 126, "A. First phase", FILL_A)
xa, wa = 14, 23
steps_a = [
    "Create project,\nupload dataset",
    "Select target column",
    "Clean: drop duplicate\nand empty rows; profile",
    "Stratified split\ntrain 70 / val 10 / test 20",
    "Leakage-safe\npreprocessing fitted\non train only (impute,\nscale, ordinal encode)",
    "Train model\n(Random Forest default;\ngrid search, 5-fold CV)",
    "Check of first model:\nbootstrap interval of\nmacro-F1 vs guessing",
    "Register champion:\nregistry, MLflow,\nreference state",
]
ys_a = [119, 108, 97, 85.5, 71, 56, 42, 28]
hs_a = [7, 5.5, 7, 7, 11, 9, 9, 8]
for i, (t, y, h) in enumerate(zip(steps_a, ys_a, hs_a)):
    box(xa, y, wa, h, t, size=6.6)
    if i:
        arrow(xa, ys_a[i - 1] - hs_a[i - 1] / 2 - 0.5, xa, y + h / 2 + 0.5)
box(xa, 12, wa, 7, "Deployed champion\n(monitored in B)", fill=ENGINE, edge=ENGINE, color="white", bold=True, size=6.8)
arrow(xa, ys_a[-1] - hs_a[-1] / 2 - 0.5, xa, 16)

# ---------------------------------------------------------------- Phase B
lane(29, 2, 70, 126, "B. AMDA loop (every batch)", FILL_B)
xb = 64
box(xb, 118.5, 52, 7, "Batch X_t scored by the deployed champion\n(labels y_t when available)", bold=True, size=6.8)

ev = [
    (38.0, "Drift score s_j\n0.4 KS + 0.3 W1\n+ 0.3 JS\nD_t = mean of s_j"),
    (54.5, "Severity\ncalibrated limits\n\u03b81 = P95, \u03b82 = P99"),
    (71.0, "Performance\n\u0394_t = F1_ref \u2212 F1_t\nbootstrap, B = 1000"),
    (87.5, "Older models\ndistance to batch,\nmeasured gain"),
]
for x, t in ev:
    box(x, 101, 15.5, 12, t, size=6.1)
    arrow(xb, 114.5, x, 107.5)
box(xb, 86, 63, 5.5, "Evidence z_t   \u00b7   change in missing values \u2265 0.40 \u2192 SKIP", size=6.5)
for x, _ in ev:
    arrow(x, 94.5, x, 89.2)

box(xb, 74.5, 63, 10, "Fixed decision rule (AMDA-R)\n"
                     "U(a) = \u03c1(a) \u00b7 b(a) / \u03c4 \u2212 \u03bb \u00b7 c(a),   b = lower 95% bound\n"
                     "only possible actions  \u00b7  ties go to the milder action",
    fill=ENGINE, edge=ENGINE, color="white", size=6.6)
arrow(xb, 83.2, xb, 79.8)

acts = [(36, "RETRAIN\non batch (80%)"), (52, "UPDATE\npartial_fit (SGD)"),
        (68, "REUSE\nformer champion"), (84, "SKIP\nkeep champion")]
for x, t in acts:
    box(x, 59, 14, 7, t, fill=DECIDE, size=6.2)
    arrow(xb, 69.3, x, 62.7)

box(52, 46, 46, 5.5, "Human approval", size=6.6)
for x, _ in acts[:3]:
    arrow(x, 55.3, x, 48.9)

box(52, 34, 46, 8, "Gate (test rows: 20% of the batch)\n"
                   "\u0394F1 \u2265 0.01  \u00b7  bootstrap interval > 0  \u00b7  enough rows", fill=GATE, size=6.3)
arrow(52, 43.1, 52, 38.2)

box(41, 19, 19, 7, "PROMOTE\nold champion goes\nto the archive", fill=ENGINE, edge=ENGINE, color="white", size=6.2)
box(63, 19, 19, 7, "REJECT\nchampion stays", size=6.3)
arrow(46, 29.9, 42, 22.7, "pass", lx=-3)
arrow(58, 29.9, 62, 22.7, "fail", lx=3)

box(89.5, 34, 14, 10, "LLM (Groq)\nexplains the\nrecorded decision;\ncannot change it", size=6.0)
arrow(93.5, 69.3, 93.5, 39.2, ls=(0, (3, 2)), style="-")
arrow(79, 55.3, 79, 9.6)                       # SKIP goes straight to the audit log

box(xb, 7, 63, 5, "Record everything; score the candidate on the next batch to update \u03c1(a)", size=6.4)
arrow(41, 15.3, 41, 9.6)
arrow(63, 15.3, 63, 9.6)

out = Path(__file__).resolve().parent / "fig1_amda_workflow_v4.png"
fig.savefig(out, dpi=300, bbox_inches="tight", facecolor="white")
print(out)

# ---------------------------------------------------------------- Fig. 4: ELEC2, Random Forest, macro-F1 against cost
import csv  # noqa: E402

root = Path(__file__).resolve().parents[2]
rows = {r["variant"]: r for r in csv.DictReader(open(root / "experiments/results/paper_v2/analysis/summary.csv"))
        if r["stream"] == "ELEC2" and r["model"] == "rf"}
points = {"A0": ("A0", (-6, 13)), "A0NG": ("A0 without gate", (-34, 10)), "A1": ("A1 (no REUSE)", (-22, -19)), "A2": ("A2 (no cost)", (-10, 11)),
          "B0": ("B0 static", (9, -3)), "B1": ("B1 periodic", (-20, -17)), "B2": ("B2 drift-triggered", (-42, 10))}
fig, ax = plt.subplots(figsize=(5.4, 3.5))
for v, (name, off) in points.items():
    x, y, sd = (float(rows[v][k]) for k in ("cost_mean", "macro_f1_mean", "macro_f1_sd"))
    ax.errorbar(x, y, yerr=sd, fmt="o", ms=6, capsize=2.5, lw=1, color=ENGINE if v.startswith("A") else "#6b6a66")
    ax.annotate(name, (x, y), xytext=off, textcoords="offset points", fontsize=8, color=INK)
ax.set_xlabel("Total cost (1 = one retraining)", fontsize=9)
ax.set_ylabel("Average macro-F1", fontsize=9)
ax.set_xlim(-6, 142)
ax.set_ylim(0.56, 0.77)
ax.tick_params(labelsize=8)
ax.grid(color="#e4e3df", lw=0.6)
ax.set_axisbelow(True)
ax.spines[["top", "right"]].set_visible(False)
fig.savefig(out.with_name("fig4_elec2_f1_vs_cost_v4.png"), dpi=300, bbox_inches="tight", facecolor="white")
