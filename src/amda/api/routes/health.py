"""Health and System Information Endpoints."""

from __future__ import annotations
from fastapi import APIRouter
from typing import Dict, Any
from datetime import datetime, timezone
import os

from ...persistence import get_persistence_mode
from ...config.loader import load_protocol

router = APIRouter(tags=["Health & System"])


@router.get("/health")
def get_health() -> Dict[str, Any]:
    """Returns system health, persistence mode, and dependency status."""
    persistence_mode = get_persistence_mode()
    groq_configured = bool(os.getenv("GROQ_API_KEY", "").strip())

    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "platform": "AMDA (Adaptive Model Drift-Aware Autonomous MLOps)",
        "version": "1.0.0",
        "persistence": {
            "mode": persistence_mode,
            "supabase_connected": persistence_mode == "supabase_cloud",
        },
        "integrations": {
            "groq_configured": groq_configured,
            "llm_mode": "Groq LLM" if groq_configured else "Deterministic Fallback (A5_AMDA_NO_LLM)",
            "mlflow": "enabled",
            "dvc": "enabled",
        },
    }


@router.get("/info")
def get_system_info() -> Dict[str, Any]:
    """Returns platform metadata and frozen experiment protocol information."""
    protocol = load_protocol("protocol_v1.yaml")
    return {
        "platform": "AMDA Research Platform",
        "version": "1.0.0",
        "protocol": {
            "name": protocol.name,
            "version": protocol.version,
            "seeds": protocol.seeds,
            "frozen": True,
        },
        "drift_weights": {
            "alpha_ks": protocol.severity.alpha,
            "beta_w": protocol.severity.beta,
            "gamma_js": protocol.severity.gamma,
        },
        "thresholds": {
            "theta_1": protocol.severity.theta_1,
            "theta_2": protocol.severity.theta_2,
        },
    }
