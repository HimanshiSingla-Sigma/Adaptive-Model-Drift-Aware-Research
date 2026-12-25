"""Fig. 1 of paper v7: the AMDA workflow as implemented (platform code + policy v1.3), in a wide layout that fits on
the page together with text. Same content as make_figures_v4.py. Output: fig1_amda_workflow_v7.png
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

INK, INK_2, LINE = "#0b0b0b", "#52514e", "#3d3c39"
FILL_A, FILL_B = "#f3f2ef", "#eaf1fb"
ENGINE, DECIDE, GATE = "#2a78d6", "#fff4d6", "#e7f6ef"

fig, ax = plt.subplots(figsize=(6.6, 3.95))          # 20 units per inch
fig.subplots_adjust(0, 0, 1, 1)
ax.set_xlim(0, 132)
ax.set_ylim(0, 79)
ax.axis("off")


def box(x, y, w, h, text, fill="white", edge=LINE, bold=False, size=6.4, color=INK):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0,rounding_size=0.9",
                                facecolor=fill, edgecolor=edge, linewidth=0.8))
    ax.text(x, y, text, ha="center", va="center", fontsize=size, color=color,
            fontweight="bold" if bold else "normal", linespacing=1.25)


def arrow(x1, y1, x2, y2, ls="-", style="-|>"):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style, mutation_scale=7, color=LINE, linewidth=0.8,
                                 linestyle=ls, shrinkA=0, shrinkB=0))


def line(xs, ys):
    ax.plot(xs, ys, color=LINE, lw=0.8, solid_capstyle="butt")


def lane(y, h, title, fill):
    ax.add_patch(FancyBboxPatch((1, y), 130, h, boxstyle="round,pad=0,rounding_size=1.2", facecolor=fill,
                                edgecolor=INK_2, linewidth=0.7))
    ax.text(3.5, y + h - 2.6, title, ha="left", va="center", fontsize=7.4, color=INK, fontweight="bold")


# ---------------------------------------------------------------- Phase A: left to right
lane(62, 16, "A. First phase (once)", FILL_A)
steps = ["Upload dataset,\nselect target", "Clean the data; split\n70 / 10 / 20", "Impute, scale, encode\n(fit on train only)",
         "Train: grid search,\n5-fold CV", "Check: clearly better\nthan guessing?", "Deployed\nchampion"]
wa, xa = 18.4, [12.7 + 21.3 * i for i in range(6)]
for i, (x, t) in enumerate(zip(xa, steps)):
    last = i == 5
    box(x, 67.6, wa, 7.6, t, fill=ENGINE if last else "white", edge=ENGINE if last else LINE, color="white" if last else INK,
        bold=last, size=5.6 if not last else 6.6)
    if i:
        arrow(xa[i - 1] + wa / 2, 67.6, x - wa / 2, 67.6)

# ---------------------------------------------------------------- Phase B: left to right
lane(1, 59.5, "B. AMDA loop (every batch)", FILL_B)
rows = [48.5, 38.7, 28.9, 19.1]
box(11.5, 33.8, 16.5, 15, "New batch $X_t$,\nscored by the\nchampion\n(labels $y_t$ when\navailable)", bold=False, size=6.3)
ev = ["Drift score $D_t$\n0.4 KS + 0.3 W + 0.3 JS", "Severity limits\n95th and 99th percentile", "Loss of macro-F1, $\\Delta_t$\n1,000 bootstrap samples",
      "Older models: distance\nto batch, measured gain"]
for y, t in zip(rows, ev):
    box(37.5, y, 24.5, 8, t, size=6.1)
    arrow(22.5, y, 25.25, y)
    line([49.75, 52.5], [y, y])
line([19.75, 22.5], [33.8, 33.8])
line([22.5, 22.5], [rows[3], rows[0]])
line([52.5, 52.5], [rows[3], rows[0]])
arrow(52.5, 38.7, 55, 38.7)

box(66, 38.7, 22, 27.6, "Fixed decision rule\n(AMDA-R)\n\n$U = \\rho\\, b\\, /\\, \\tau - \\lambda\\, c$\n$b$: lower 95% bound\n$c$: measured cost\n\nmany missing values\n$\\rightarrow$ SKIP",
    fill=ENGINE, edge=ENGINE, color="white", size=6.5)
box(66, 15.4, 22, 8.6, "Language model explains\nthe decision, but cannot\nchange it", size=5.8)
arrow(66, 24.9, 66, 19.7, ls=(0, (3, 2)), style="-")

line([77, 79.8], [38.7, 38.7])
line([79.8, 79.8], [rows[3], rows[0]])
acts = ["RETRAIN\non 80% of the batch", "UPDATE\n(SGD only)", "REUSE\nformer champion", "SKIP\nkeep champion"]
for i, (y, t) in enumerate(zip(rows, acts)):
    box(92, y, 19, 8, t, fill=DECIDE, size=6.1)
    arrow(79.8, y, 82.5, y)
    if i < 3:
        line([101.5, 103.6], [y, y])
line([103.6, 103.6], [rows[2], rows[0]])
arrow(103.6, rows[0], 106, rows[0])

box(117.5, 48.5, 23, 6, "Human approval", size=6.4)
arrow(117.5, 45.5, 117.5, 42.6)
box(117.5, 37.4, 23, 10.4, "Gate (test rows)\n$\\Delta F \\geq 0.01$, interval > 0,\nenough rows", fill=GATE, size=6.1)
arrow(111.5, 32.2, 111.5, 26)
arrow(123.5, 32.2, 123.5, 26)
ax.text(110.6, 29.4, "pass", fontsize=5.8, color=INK_2, ha="right", va="center", fontweight="bold")
ax.text(124.4, 29.4, "fail", fontsize=5.8, color=INK_2, ha="left", va="center", fontweight="bold")
box(111.5, 20.5, 11, 11, "PROMOTE\nold one to\narchive", fill=ENGINE, edge=ENGINE, color="white", size=5.8)
box(123.5, 20.5, 11, 11, "REJECT\nchampion\nstays", size=5.8)

box(66, 5.8, 126, 5, "Record everything; compare the candidate with the old champion on the next batch to update $\\rho$", size=6.4)
for x, y in ((92, 15.1), (111.5, 15), (123.5, 15)):
    arrow(x, y, x, 8.3)

out = Path(__file__).resolve().parent / "fig1_amda_workflow_v7.png"
fig.savefig(out, dpi=300, facecolor="white")
print(out)
