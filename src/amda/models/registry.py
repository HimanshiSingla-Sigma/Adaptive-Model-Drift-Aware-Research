"""Model Registry, Artifact Packaging, and Lineage Tracking."""

from __future__ import annotations
import os
import json
import shutil
import tempfile
import threading
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple
import joblib

from .artifacts import file_sha256, register_trusted_artifact_root, safe_load_artifact
from ..storage import ensure_local, local_path_for, persist

# Serializes manifest read-modify-write across registry instances in this process.
_MANIFEST_LOCK = threading.RLock()


@dataclass
class RegisteredModel:
    model_id: str
    model_name: str
    version_number: int
    model_type: str
    task_type: str
    artifact_path: str
    preprocessor_path: str
    metrics: Dict[str, Any]
    feature_schema: Dict[str, Any]
    status: str # 'candidate', 'active', 'archived', 'rejected'
    parent_version_id: Optional[str] = None
    created_at: Optional[str] = None
    project_id: Optional[str] = None
    user_id: Optional[str] = None
    artifact_hashes: Optional[Dict[str, str]] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ModelRegistry:
    """Manages versioned model artifacts, preprocessing pipelines, and lineage."""

    def __init__(self, base_storage_dir: str = "artifacts/models"):
        self.base_dir = Path(base_storage_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_file = self.base_dir / "registry_manifest.json"
        self._models: Dict[str, RegisteredModel] = {}
        register_trusted_artifact_root(self.base_dir)
        self._load_manifest()

    def _load_manifest(self) -> None:
        """Reloads the shared manifest from disk. A corrupt manifest raises instead of silently emptying the registry."""
        models: Dict[str, RegisteredModel] = {}
        ensure_local(self.manifest_file)  # a fresh server restores the index from durable storage
        if self.manifest_file.exists():
            with open(self.manifest_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            for item in data.values():
                model = RegisteredModel(**item)
                models[model.model_id] = model
        self._models = models

    def _save_manifest(self) -> None:
        """Atomically replaces the manifest file (write to temp file, then rename)."""
        data = {m_id: m.to_dict() for m_id, m in self._models.items()}
        fd, tmp_path = tempfile.mkstemp(dir=str(self.base_dir), prefix=".manifest_", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, default=str)
            os.replace(tmp_path, self.manifest_file)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise
        persist(self.manifest_file)

    def register_model(
        self,
        model_name: str,
        model_obj: Any,
        preprocessor_obj: Any,
        metrics: Dict[str, Any],
        feature_schema: Dict[str, Any],
        task_type: str = "binary_classification",
        status: str = "candidate",
        parent_version_id: Optional[str] = None,
        project_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> RegisteredModel:
        """Packages, versions, and registers a trained candidate model with project-scoped isolation."""
        with _MANIFEST_LOCK:
            # Re-read the shared manifest so entries written by other registry instances are not lost
            self._load_manifest()
            return self._register_model_locked(
                model_name, model_obj, preprocessor_obj, metrics, feature_schema,
                task_type, status, parent_version_id, project_id, user_id,
            )

    def _register_model_locked(
        self,
        model_name: str,
        model_obj: Any,
        preprocessor_obj: Any,
        metrics: Dict[str, Any],
        feature_schema: Dict[str, Any],
        task_type: str,
        status: str,
        parent_version_id: Optional[str],
        project_id: Optional[str],
        user_id: Optional[str],
    ) -> RegisteredModel:
        # Determine next version number within project scope
        existing_versions = [
            m.version_number
            for m in self._models.values()
            if m.model_name == model_name and (project_id is None or m.project_id == project_id)
        ]
        next_version = max(existing_versions, default=0) + 1

        if project_id:
            version_dir = self.base_dir / str(project_id) / model_name / f"v{next_version}"
            model_id = f"{project_id}_{model_name}_v{next_version}"
        else:
            version_dir = self.base_dir / model_name / f"v{next_version}"
            model_id = f"{model_name}_v{next_version}"

        version_dir.mkdir(parents=True, exist_ok=True)

        artifact_file = version_dir / "model.joblib"
        preprocessor_file = version_dir / "preprocessor.joblib"
        metadata_file = version_dir / "metadata.json"

        # Save artifacts
        joblib.dump(model_obj, artifact_file)
        if hasattr(preprocessor_obj, "save"):
            preprocessor_obj.save(str(preprocessor_file))
        else:
            joblib.dump(preprocessor_obj, preprocessor_file)

        model_type = model_obj.__class__.__name__

        metadata = {
            "model_id": model_id,
            "model_name": model_name,
            "version_number": next_version,
            "model_type": model_type,
            "task_type": task_type,
            "artifact_path": str(artifact_file),
            "preprocessor_path": str(preprocessor_file),
            "metrics": metrics,
            "feature_schema": feature_schema,
            "status": status,
            "parent_version_id": parent_version_id,
            "project_id": str(project_id) if project_id else None,
            "user_id": str(user_id) if user_id else None,
            "artifact_hashes": {
                artifact_file.name: file_sha256(artifact_file),
                preprocessor_file.name: file_sha256(preprocessor_file),
            },
        }

        with open(metadata_file, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2, default=str)

        # Durable copies before the entry is recorded (StorageError aborts the registration)
        for stored_file in (artifact_file, preprocessor_file, metadata_file):
            persist(stored_file)

        reg_model = RegisteredModel(**metadata)
        self._models[model_id] = reg_model
        self._save_manifest()
        return reg_model

    def get_active_model(
        self,
        model_name: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> Optional[RegisteredModel]:
        """Retrieves currently active incumbent model scoped to project."""
        for model in self._models.values():
            if model.status == "active":
                if model_name is not None and model.model_name != model_name:
                    continue
                if project_id is not None and model.project_id != project_id:
                    continue
                return model
        return None

    def promote_to_active(self, model_id: str) -> RegisteredModel:
        """Promotes a registry entry to active and archives every other active entry of the same project."""
        with _MANIFEST_LOCK:
            self._load_manifest()
            target = self._models.get(model_id)
            if not target:
                raise KeyError(f"Model ID '{model_id}' not found in registry.")

            # One active entry per project (candidates are registered under a different model_name)
            for m in self._models.values():
                if m.model_id != target.model_id and m.status == "active":
                    same_scope = (
                        m.project_id == target.project_id
                        if target.project_id
                        else m.model_name == target.model_name
                    )
                    if same_scope:
                        m.status = "archived"

            target.status = "active"
            self._save_manifest()
            return target

    def set_status(self, model_id: str, status: str) -> RegisteredModel:
        """Updates the lifecycle status of one registry entry (e.g. 'rejected')."""
        with _MANIFEST_LOCK:
            self._load_manifest()
            target = self._models.get(model_id)
            if not target:
                raise KeyError(f"Model ID '{model_id}' not found in registry.")
            target.status = status
            self._save_manifest()
            return target

    def find_by_artifact_path(self, artifact_path: str) -> Optional[RegisteredModel]:
        """Resolves the registry entry that owns a model artifact path."""
        self._load_manifest()
        wanted = local_path_for(artifact_path)
        for m in self._models.values():
            if local_path_for(m.artifact_path) == wanted:
                return m
        return None

    def rollback(self, model_name: str, project_id: Optional[str] = None) -> Optional[RegisteredModel]:
        """Rolls back from active model to its immediate parent version within project scope."""
        with _MANIFEST_LOCK:
            self._load_manifest()
            active = self.get_active_model(model_name, project_id=project_id)
            if not active or not active.parent_version_id:
                return None

            parent = self._models.get(active.parent_version_id)
            if parent:
                active.status = "archived"
                parent.status = "active"
                self._save_manifest()
                return parent
            return None

    def load_model_artifacts(
        self,
        model_id: str,
        project_id: Optional[str] = None,
    ) -> Tuple[Any, Any]:
        """Loads fitted model object and preprocessor object from disk verifying project scope."""
        m = self._models.get(model_id)
        if not m:
            raise KeyError(f"Model ID '{model_id}' not found in registry.")
        if project_id is not None and m.project_id and m.project_id != project_id:
            raise PermissionError(f"Access denied: Model '{model_id}' does not belong to project '{project_id}'")
        hashes = m.artifact_hashes or {}
        model_obj = safe_load_artifact(m.artifact_path, hashes.get(Path(m.artifact_path).name))
        preprocessor_obj = safe_load_artifact(m.preprocessor_path, hashes.get(Path(m.preprocessor_path).name))
        return model_obj, preprocessor_obj

    def list_models(self) -> List[RegisteredModel]:
        return list(self._models.values())
