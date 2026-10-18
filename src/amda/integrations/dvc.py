"""DVC Data & Pipeline Versioning Integration."""

from __future__ import annotations
import hashlib
import json
from pathlib import Path
from typing import Dict, Any, Optional


class DVCTracker:
    """Manages DVC dataset and artifact version metadata."""

    def __init__(self, dvc_dir: str = ".dvc_meta"):
        self.dvc_dir = Path(dvc_dir)
        self.dvc_dir.mkdir(parents=True, exist_ok=True)

    def track_file(self, target_path: str, stage_name: str) -> Dict[str, Any]:
        """Generates a DVC-compatible metadata record for a file."""
        p = Path(target_path)
        if not p.exists():
            raise FileNotFoundError(f"Target file does not exist: {p}")

        # Compute MD5 and SHA-256
        hasher_md5 = hashlib.md5()
        hasher_sha = hashlib.sha256()
        with open(p, "rb") as f:
            while chunk := f.read(65536):
                hasher_md5.update(chunk)
                hasher_sha.update(chunk)

        meta = {
            "stage_name": stage_name,
            "path": str(p),
            "size_bytes": p.stat().st_size,
            "md5": hasher_md5.hexdigest(),
            "sha256": hasher_sha.hexdigest(),
        }

        dvc_file = self.dvc_dir / f"{stage_name}.dvc.json"
        with open(dvc_file, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)

        return meta

    def get_metadata(self, stage_name: str) -> Optional[Dict[str, Any]]:
        """Retrieves stored DVC metadata for a stage."""
        dvc_file = self.dvc_dir / f"{stage_name}.dvc.json"
        if dvc_file.exists():
            with open(dvc_file, "r", encoding="utf-8") as f:
                return json.load(f)
        return None
