"""AMDA Agentic Interpretation and LLM Explanations."""

from .groq_client import get_groq_llm, synthesize_deterministic_evidence
from .explainer import explain_adaptation_evidence, ExplanationOutput

__all__ = [
    "get_groq_llm",
    "synthesize_deterministic_evidence",
    "explain_adaptation_evidence",
    "ExplanationOutput",
]
