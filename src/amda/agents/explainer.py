"""Evidence-Grounded Natural Language Explainer powered by Groq LLM."""

from __future__ import annotations
import json
import logging
from typing import Dict, Any, Optional
from dataclasses import dataclass

from .groq_client import get_groq_llm, synthesize_deterministic_evidence

logger = logging.getLogger("amda.agents.explainer")


SYSTEM_PROMPT = """You are the AMDA (Adaptive Model Drift-Aware Autonomous MLOps) Evidence Synthesis Agent.
Your role is to interpret the verified mathematical evidence and explain the authoritative deterministic adaptation decision.

STRICT CONSTRAINTS:
1. The authoritative adaptation action has ALREADY been decided deterministically by Algorithm 1. You CANNOT change, question, or propose a different action.
2. NEVER invent, extrapolate, or alter any metrics, p-values, degradation percentages, SHAP values, or sample counts.
3. Faithfully explain the relationship between:
   - The detected covariate drift (KS, Wasserstein, JS divergence, PSI)
   - The predictive performance degradation (if labels are present)
   - The Explainable AI attributions (SHAP values and feature importance)
   - The candidate validation outcome (whether the newly trained model outperformed the incumbent by the required margin)
4. Keep the explanation concise, professional, mathematically rigorous, and suitable for an MLOps research audit report.
"""


@dataclass
class ExplanationOutput:
    summary_markdown: str
    model_name: str
    is_llm_generated: bool
    raw_response: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "summary_markdown": self.summary_markdown,
            "model_name": self.model_name,
            "is_llm_generated": self.is_llm_generated,
        }


def explain_adaptation_evidence(
    evidence_payload: Dict[str, Any],
    groq_model: Optional[str] = None,
) -> ExplanationOutput:
    """Interprets verified AMDA evidence using Groq LLM or deterministic fallback."""
    llm = get_groq_llm(model_name=groq_model)

    if llm is None:
        # Fallback to deterministic synthesis
        summary = synthesize_deterministic_evidence(evidence_payload)
        return ExplanationOutput(
            summary_markdown=summary,
            model_name="deterministic_rule_engine",
            is_llm_generated=False,
        )

    # Format structured prompt for Groq
    user_prompt = f"""Synthesize and interpret the following verified AMDA monitoring and adaptation evidence:

```json
{json.dumps(evidence_payload, indent=2, default=str)}
```

Generate an executive MLOps research summary with the following sections:
1. Executive Decision Summary (Action, Rationale, Algorithm Gate)
2. Distributional Shift & Mathematical Drift Analysis (Key metrics, top features)
3. Explainable AI & Feature Impact Attribution (SHAP vs drift alignment)
4. Model Performance & Validation Audit (Incumbent vs Candidate validation margin)
"""

    try:
        from langchain_core.messages import SystemMessage, HumanMessage
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_prompt),
        ]
        response = llm.invoke(messages)
        content = response.content if hasattr(response, "content") else str(response)

        return ExplanationOutput(
            summary_markdown=content,
            model_name=groq_model or os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            is_llm_generated=True,
            raw_response=content,
        )

    except Exception as exc:
        logger.warning(f"Groq API call failed: {exc}. Falling back to deterministic synthesis.")
        summary = synthesize_deterministic_evidence(evidence_payload)
        return ExplanationOutput(
            summary_markdown=summary,
            model_name=f"deterministic_fallback ({str(exc)[:40]})",
            is_llm_generated=False,
        )
