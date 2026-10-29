"""Safe loading of serialized model and preprocessor artifacts.

joblib/pickle deserialization executes code, so artifacts are only loaded from
trusted storage roots and, when the registry recorded a SHA-256 fingerprint in
the sibling metadata.json, only if the file still matches it.
"""

from __future__ import annotations
import os
import json
import hashlib
import logging
from pathlib import Path
from typing import Any, Optional, Set, Union

import joblib

from ..storage import ensure_local

logger = logging.getLogger("amda.models.artifacts")

_TRUSTED_ROOTS: Set[Path] = set()


class UnsafeArtifactError(RuntimeError):
    """Raised when an artifact path is outside trusted storage or fails integrity verification."""


def register_trusted_artifact_root(path: Union[str, Path]) -> None:
    """Marks a directory (e.g. a ModelRegistry base_dir) as trusted artifact storage."""
    _TRUSTED_ROOTS.add(Path(path).resolve())


def trusted_artifact_roots() -> Set[Path]:
    default_root = Path(os.getenv("AMDA_ARTIFACTS_ROOT", "artifacts")).resolve()
    return {default_root} | set(_TRUSTED_ROOTS)


def file_sha256(path: Union[str, Path]) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _recorded_sha256(path: Path) -> Optional[str]:
    """Returns the fingerprint recorded for this file in the sibling registry metadata.json, if any."""
    meta_path = ensure_local(path.parent / "metadata.json")
    if not meta_path.is_file():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    hashes = meta.get("artifact_hashes") or {}
    return hashes.get(path.name)


def safe_load_artifact(path: Union[str, Path], expected_sha256: Optional[str] = None) -> Any:
    """Loads a joblib artifact after trusted-root containment and integrity checks."""
    if path is None or not str(path).strip():
        raise UnsafeArtifactError("Artifact path is empty.")

    # Fetch from durable storage when missing locally (legacy paths are translated); containment is checked below
    resolved = ensure_local(path).resolve()
    if not any(resolved.is_relative_to(root) for root in trusted_artifact_roots()):
        raise UnsafeArtifactError(
            f"Refusing to deserialize artifact outside trusted storage: '{path}'."
        )
    if not resolved.is_file():
        raise FileNotFoundError(f"Artifact file not found: '{path}'.")

    expected = expected_sha256 or _recorded_sha256(resolved)
    if expected:
        actual = file_sha256(resolved)
        if actual != expected:
            raise UnsafeArtifactError(
                f"Artifact integrity check failed for '{path}': recorded sha256 does not match file contents."
            )
    else:
        logger.debug("No recorded fingerprint for artifact '%s'; loaded with containment check only.", path)

    return joblib.load(resolved)
