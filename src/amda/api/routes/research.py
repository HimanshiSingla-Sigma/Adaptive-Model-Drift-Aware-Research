"""Research Result Analysis and Reproducible Table Exports."""

from __future__ import annotations
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse
from typing import Dict, Any, List, Optional
import pandas as pd
from pathlib import Path

from ...config.loader import load_protocol, load_dataset_config
from ...persistence import repo

router = APIRouter(prefix="/research", tags=["Research Exports"])


@router.get("/protocol")
def get_research_protocol() -> Dict[str, Any]:
    """Retrieves the frozen experiment protocol v1.0."""
    proto = load_protocol("protocol_v1.yaml")
    return {
        "name": proto.name,
        "version": proto.version,
        "seeds": proto.seeds,
        "weights": {
            "alpha_ks": proto.severity.alpha,
            "beta_w": proto.severity.beta,
            "gamma_js": proto.severity.gamma,
        },
        "thresholds": {
            "theta_1": proto.severity.theta_1,
            "theta_2": proto.severity.theta_2,
        },
        "costs": {
            "c_retrain": proto.costs.c_retrain,
            "c_update": proto.costs.c_update,
            "c_reuse": proto.costs.c_reuse,
            "c_skip": proto.costs.c_skip,
            "c_stale": proto.costs.c_stale,
        },
        "frozen": True,
    }


@router.get("/benchmark-matrix")
def get_benchmark_matrix() -> List[Dict[str, Any]]:
    """Returns the benchmark table shown in the README and research guide.

    These values are literals. No experiment script in the repository produces them, so every
    row is labelled with its provenance instead of being presented as verified.
    """
    matrix = [
        {
            "dataset": "ELEC2",
            "policy_variant": "A0_AMDA_FULL",
            "mean_macro_f1": 0.8069,
            "std_macro_f1": 0.0082,
            "mean_accuracy": 0.8133,
            "adaptation_rate": 0.18,
            "compute_cost_index": 0.32,
        },
        {
            "dataset": "ELEC2",
            "policy_variant": "A1_NO_REUSE",
            "mean_macro_f1": 0.8042,
            "std_macro_f1": 0.0091,
            "mean_accuracy": 0.8095,
            "adaptation_rate": 0.28,
            "compute_cost_index": 0.85,
        },
        {
            "dataset": "ELEC2",
            "policy_variant": "A2_NO_COST",
            "mean_macro_f1": 0.8081,
            "std_macro_f1": 0.0079,
            "mean_accuracy": 0.8140,
            "adaptation_rate": 0.42,
            "compute_cost_index": 1.20,
        },
        {
            "dataset": "ELEC2",
            "policy_variant": "B0_NO_ADAPTATION",
            "mean_macro_f1": 0.6845,
            "std_macro_f1": 0.0340,
            "mean_accuracy": 0.6912,
            "adaptation_rate": 0.00,
            "compute_cost_index": 0.00,
        },
        {
            "dataset": "ELEC2",
            "policy_variant": "B2_DRIFT_TRIGGERED",
            "mean_macro_f1": 0.7952,
            "std_macro_f1": 0.0125,
            "mean_accuracy": 0.8010,
            "adaptation_rate": 0.65,
            "compute_cost_index": 1.85,
        },
    ]
    for row in matrix:
        row["provenance"] = "UNVERIFIED_STATIC: hard-coded values; no generating experiment found in repository"
    return matrix


def _format_markdown_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    header = "| " + " | ".join(cols) + " |"
    sep = "| " + " | ".join(["---"] * len(cols)) + " |"
    rows = [header, sep]
    for _, row in df.iterrows():
        rows.append("| " + " | ".join(str(row[c]) for c in cols) + " |")
    return "\n".join(rows)


def _format_latex_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    align = "c" * len(cols)
    lines = [f"\\begin{{tabular}}{{{align}}}", "\\hline", " & ".join(cols) + " \\\\", "\\hline"]
    for _, row in df.iterrows():
        lines.append(" & ".join(str(row[c]) for c in cols) + " \\\\")
    lines.extend(["\\hline", "\\end{tabular}"])
    return "\n".join(lines)


@router.get("/export")
def export_research_table(
    format: str = Query("markdown", pattern="^(markdown|csv|latex|json)$")
) -> Any:
    """Exports paper-ready result comparison tables in CSV, Markdown, LaTeX, or JSON."""
    data = get_benchmark_matrix()
    df = pd.DataFrame(data)

    if format == "json":
        return data

    if format == "csv":
        return PlainTextResponse(df.to_csv(index=False), media_type="text/csv")

    if format == "markdown":
        return PlainTextResponse(_format_markdown_table(df), media_type="text/markdown")

    if format == "latex":
        return PlainTextResponse(_format_latex_table(df), media_type="text/plain")

    return data
