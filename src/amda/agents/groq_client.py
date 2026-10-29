"""Groq LLM Client with Deterministic Offline Fallback for AMDA."""

from __future__ import annotations
import os
import json
import logging
from typing import Dict, Any, Optional
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("amda.agents.groq")


def get_groq_llm(model_name: Optional[str] = None, temperature: float = 0.1) -> Optional[Any]:
    """Instantiates the Groq Chat model if GROQ_API_KEY is configured."""
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        logger.info("GROQ_API_KEY not found in environment; operating in deterministic offline mode (A5_AMDA_NO_LLM).")
        return None

    target_model = model_name or os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()

    try:
        from langchain_groq import ChatGroq
        llm = ChatGroq(
            groq_api_key=api_key,
            model_name=target_model,
            temperature=temperature,
            max_retries=2,
            timeout=15.0,
        )
        return llm
    except Exception as exc:
        logger.warning(f"Failed to instantiate ChatGroq: {exc}. Falling back to deterministic mode.")
        return None


def synthesize_deterministic_evidence(evidence_dict: Dict[str, Any]) -> str:
    """Generates an auditable, deterministic markdown synthesis of mathematical evidence.

    Used when Groq is offline, disabled, or in ablation A5_AMDA_NO_LLM.
    Strictly reports verified numerical values without hallucination.
    """
    decision = evidence_dict.get("decision", {})
    action = decision.get("selected_action", "SKIP")
    reason = decision.get("decision_reason", "No reason recorded")
    variant = decision.get("policy_variant", "A0")

    severity = evidence_dict.get("drift_severity", 0.0)
    category = evidence_dict.get("severity_category", "unknown").upper()
    degradation = evidence_dict.get("performance_degradation", 0.0)
    labels_avail = evidence_dict.get("labels_available", False)

    top_features = evidence_dict.get("top_drifting_features", [])
    top_feat_str = ", ".join([f"{f.get('feature', 'N/A')} (S={f.get('severity', 0.0):.4f})" for f in top_features[:3]]) or "None detected"

    val_res = evidence_dict.get("candidate_validation") or {}
    if not val_res:
        # No candidate was trained (e.g. SKIP): there is no validation to report
        val_line = "Not run (no candidate trained for this action)"
    else:
        val_status = "PASSED" if val_res.get("passed", False) else "FAILED / REJECTED"
        val_line = f"Status: **{val_status}** (Holdout Gain: {val_res.get('gain', 0.0):+.4f}, Threshold >= +0.0100)"

    summary = (
        f"### AMDA Authoritative Decision Synthesis (Deterministic Engine)\n\n"
        f"- **Authoritative Action**: `{action}`\n"
        f"- **Policy Variant**: `{variant}`\n"
        f"- **Mathematical Rationale**: {reason}\n"
        f"- **Drift Severity**: Aggregate D_t = {severity:.4f} (Category: **{category}**)\n"
        f"- **Top Contributing Shift Features**: {top_feat_str}\n"
        f"- **Supervised Performance Status**: "
        f"{f'Degradation Delta = {degradation:+.4f}' if labels_avail else '[UNAVAILABLE — Labels Delayed / Unsupervised Window]'}\n"
        f"- **Candidate Validation**: {val_line}\n\n"
        f"> *Note: Generated deterministically via Algorithm 1 evidence synthesis without LLM inference.*"
    )
    return summary
