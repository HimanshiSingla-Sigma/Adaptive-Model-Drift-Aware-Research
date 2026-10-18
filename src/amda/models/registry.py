"""Model Registry, Artifact Packaging, and Lineage Tracking."""

from __future__ import annotations
import json
import shutil
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, Any, Optional, List
import joblib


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

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ModelRegistry:
    """Manages versioned model artifacts, preprocessing pipelines, and lineage."""

    def __init__(self, base_storage_dir: str = "artifacts/models"):
        self.base_dir = Path(base_storage_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_file = self.base_dir / "registry_manifest.json"
        self._models: Dict[str, RegisteredModel] = {}
        self._load_manifest()

    def _load_manifest(self) -> None:
        if self.manifest_file.exists():
            try:
                with open(self.manifest_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for item in data.values():
                        model = RegisteredModel(**item)
                        self._models[model.model_id] = model
            except Exception:
                self._models = {}

    def _save_manifest(self) -> None:
        data = {m_id: m.to_dict() for m_id, m in self._models.items()}
        with open(self.manifest_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)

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
    ) -> RegisteredModel:
        """Packages, versions, and registers a trained candidate model."""
        # Determine next version number
        existing_versions = [
            m.version_number for m in self._models.values() if m.model_name == model_name
        ]
        next_version = max(existing_versions, default=0) + 1

        version_dir = self.base_dir / model_name / f"v{next_version}"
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

        model_id = f"{model_name}_v{next_version}"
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
        }

        with open(metadata_file, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2, default=str)

        reg_model = RegisteredModel(**metadata)
        self._models[model_id] = reg_model
        self._save_manifest()
        return reg_model

    def get_active_model(self, model_name: Optional[str] = None) -> Optional[RegisteredModel]:
        """Retrieves currently active incumbent model."""
        for model in self._models.values():
            if model.status == "active":
                if model_name is None or model.model_name == model_name:
                    return model
        return None

    def promote_to_active(self, model_id: str) -> RegisteredModel:
        """Promotes candidate model to active and archives prior incumbent."""
        target = self._models.get(model_id)
        if not target:
            raise KeyError(f"Model ID '{model_id}' not found in registry.")

        # Archive current active model of same name
        for m in self._models.values():
            if m.model_name == target.model_name and m.status == "active":
                m.status = "archived"

        target.status = "active"
        self._save_manifest()
        return target

    def rollback(self, model_name: str) -> Optional[RegisteredModel]:
        """Rolls back from active model to its immediate parent version."""
        active = self.get_active_model(model_name)
        if not active or not active.parent_version_id:
            return None

        parent = self._models.get(active.parent_version_id)
        if parent:
            active.status = "archived"
            parent.status = "active"
            self._save_manifest()
            return parent
        return None

    def load_model_artifacts(self, model_id: str) -> Tuple[Any, Any]:
        """Loads fitted model object and preprocessor object from disk."""
        m = self._models.get(model_id)
        if not m:
            raise KeyError(f"Model ID '{model_id}' not found in registry.")
        model_obj = joblib.load(m.artifact_path)
        preprocessor_obj = joblib.load(m.preprocessor_path)
        return model_obj, preprocessor_obj

    def list_models(self) -> List[RegisteredModel]:
        return list(self._models.values())
