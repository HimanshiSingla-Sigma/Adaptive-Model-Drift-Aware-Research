"""Fig. 1: end-to-end AMDA workflow, as implemented (platform code + policy v1.1).

Every box names something the code does; nothing aspirational. Output: paper/figures/fig1_amda_workflow.png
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
lane(1, 2, 26, 126, "A. Initial pipeline", FILL_A)
xa, wa = 14, 23
steps_a = [
    "Create project,\nupload dataset",
    "Select target column",
    "Clean: drop duplicate\nand empty rows; profile",
    "Stratified split\ntrain 70 / val 10 / test 20",
    "Leakage-safe\npreprocessing fitted\non train only (impute,\nscale, ordinal encode)",
    "Train model\n(Random Forest default,\nfixed hyperparameters)",
    "First-champion gate:\nbootstrap CI of\nmacro-F1 vs majority",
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
lane(29, 2, 70, 126, "B. AMDA adaptation loop (every monitoring batch)", FILL_B)
xb = 64
box(xb, 118.5, 52, 7, "Batch X_t scored by the deployed champion\n(labels y_t when available)", bold=True, size=6.8)

ev = [
    (38.0, "Drift score s_j\n0.4 KS + 0.3 W1\n+ 0.3 JS\nD_t = mean of s_j"),
    (54.5, "Severity\nnull-calibrated\n\u03b81 = P95, \u03b82 = P99"),
    (71.0, "Performance\n\u0394_t = F1_ref \u2212 F1_t\nbootstrap, B = 1000"),
    (87.5, "History H_t\nformer champions:\nregime distance,\npaired gain"),
]
for x, t in ev:
    box(x, 101, 15.5, 12, t, size=6.1)
    arrow(xb, 114.5, x, 107.5)
box(xb, 86, 63, 5.5, "Decision state z_t   \u00b7   data-quality gate: missingness \u0394 \u2265 0.40 \u2192 SKIP", size=6.5)
for x, _ in ev:
    arrow(x, 94.5, x, 89.2)

box(xb, 74.5, 63, 10, "Deterministic decision engine (policy v1.1)\n"
                     "U(a) = LB\u2080.\u2089\u2085(benefit_a) / \u03c4_severe \u2212 \u03bb\u00b7c_a\n"
                     "feasibility checks  \u00b7  ties broken toward SKIP",
    fill=ENGINE, edge=ENGINE, color="white", size=6.6)
arrow(xb, 83.2, xb, 79.8)

acts = [(36, "RETRAIN\non batch (80%)"), (52, "UPDATE\npartial_fit (SGD)"),
        (68, "REUSE\nformer champion"), (84, "SKIP\nkeep champion")]
for x, t in acts:
    box(x, 59, 14, 7, t, fill=DECIDE, size=6.2)
    arrow(xb, 69.3, x, 62.7)

box(52, 46, 46, 5.5, "Human approval (Decision Center)", size=6.6)
for x, _ in acts[:3]:
    arrow(x, 55.3, x, 48.9)

box(52, 34, 46, 8, "Candidate gate multi_metric_v1 (held-out 20%)\n"
                   "\u0394F1 \u2265 0.01  \u00b7  paired-bootstrap CI > 0  \u00b7  guardrails", fill=GATE, size=6.3)
arrow(52, 43.1, 52, 38.2)

box(41, 19, 19, 7, "PROMOTE\natomic swap; old\nchampion archived", fill=ENGINE, edge=ENGINE, color="white", size=6.2)
box(63, 19, 19, 7, "REJECT\nincumbent kept", size=6.3)
arrow(46, 29.9, 42, 22.7, "pass", lx=-3)
arrow(58, 29.9, 62, 22.7, "fail", lx=3)

box(89.5, 34, 14, 10, "LLM (Groq)\nexplains the\nrecorded decision;\ncannot change it", size=6.0)
arrow(93.5, 69.3, 93.5, 39.2, ls=(0, (3, 2)), style="-")
arrow(79, 55.3, 79, 9.6)                       # SKIP goes straight to the audit log

box(xb, 7, 63, 5, "Audit log: evidence, decision, approval, gate result, lineage  \u2192  next batch", size=6.4)
arrow(41, 15.3, 41, 9.6)
arrow(63, 15.3, 63, 9.6)

out = Path(__file__).resolve().parent / "fig1_amda_workflow.png"
fig.savefig(out, dpi=300, bbox_inches="tight", facecolor="white")
print(out)
