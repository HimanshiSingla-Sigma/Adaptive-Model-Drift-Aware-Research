"""Adaptation Actions and Operational Semantics."""

from __future__ import annotations
from enum import Enum


class AdaptationAction(str, Enum):
    """The four authoritative AMDA adaptation actions."""
    RETRAIN = "RETRAIN"
    UPDATE = "UPDATE"
    REUSE = "REUSE"
    SKIP = "SKIP"

    def __str__(self) -> str:
        return self.value
