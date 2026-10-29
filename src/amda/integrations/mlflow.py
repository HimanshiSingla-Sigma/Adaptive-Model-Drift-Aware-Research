"""MLflow Experiment Tracking and Model Registry Integration with SQLite Backend."""

from __future__ import annotations
import json
import os
import logging
from pathlib import Path
from typing import Dict, Any, Optional, List
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

from ..storage import StorageError, ensure_local, persist

logger = logging.getLogger("amda.integrations.mlflow")

ARTIFACTS_DIR = Path("artifacts")
ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
# Local default: SQLite. Deployment: a Postgres URI (Supabase), e.g. postgresql://...?options=-csearch_path%3Dmlflow
DEFAULT_TRACKING_URI = os.environ.get("MLFLOW_TRACKING_URI", f"sqlite:///{ARTIFACTS_DIR.absolute()}/mlflow.db")


def redact_uri(uri: Optional[str]) -> Optional[str]:
    """Tracking URI without its password, safe for logs and API responses."""
    if not uri:
        return uri
    try:
        parts = urlsplit(uri)
        if parts.password:
            netloc = parts.netloc.replace(f":{parts.password}@", ":***@")
            return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    except Exception:
        return "<redacted>"
    return uri


class MLflowTracker:
    """Manages MLflow experiment logging, tracking, and Model Registry."""

    def __init__(self, experiment_name: str = "AMDA_Adaptive_MLOps", tracking_uri: Optional[str] = None):
        self.experiment_name = experiment_name
        self.tracking_uri = tracking_uri or DEFAULT_TRACKING_URI
        self.local_log_dir = Path("artifacts/mlflow_local")
        self.local_log_dir.mkdir(parents=True, exist_ok=True)
        self._mlflow = None
        self._client = None
        self._init_mlflow()

    def _init_mlflow(self) -> None:
        try:
            import mlflow
            from mlflow.tracking import MlflowClient
            mlflow.set_tracking_uri(self.tracking_uri)
            # Model files go to durable object storage when configured (e.g. s3://<bucket>/artifacts on Supabase
            # Storage). The location is fixed when the experiment is created, so it is set only for a new experiment.
            artifact_root = os.environ.get("AMDA_MLFLOW_ARTIFACT_ROOT", "").strip()
            if artifact_root and mlflow.get_experiment_by_name(self.experiment_name) is None:
                mlflow.create_experiment(self.experiment_name, artifact_location=artifact_root)
            mlflow.set_experiment(self.experiment_name)
            self._mlflow = mlflow
            self._client = MlflowClient(tracking_uri=self.tracking_uri)
            logger.info(f"MLflow initialized with tracking URI: {redact_uri(self.tracking_uri)}")
        except Exception as exc:
            logger.warning(f"Failed to initialize MLflow: {exc}. Operating in local fallback mode.")
            self._mlflow = None
            self._client = None

    def log_and_register_model(
        self,
        model_obj: Any,
        model_name: str,
        params: Dict[str, Any],
        metrics: Dict[str, float],
        tags: Optional[Dict[str, str]] = None,
        is_champion: bool = True,
    ) -> Dict[str, Any]:
        """Logs parameters, metrics, model artifacts, and registers version in MLflow Model Registry."""
        clean_model_name = model_name.replace(" ", "_").replace("-", "_")
        run_name = f"{clean_model_name}_{'champion' if is_champion else 'candidate'}"
        run_id = f"run_{os.urandom(6).hex()}"
        version_number = 1
        stage = "Champion (Production)" if is_champion else "Candidate (Staging)"

        if self._mlflow is not None:
            try:
                with self._mlflow.start_run(run_name=run_name) as run:
                    run_id = run.info.run_id

                    # 1. Log parameters
                    for k, v in params.items():
                        self._mlflow.log_param(k, str(v)[:250])

                    # 2. Log metrics
                    for k, v in metrics.items():
                        if isinstance(v, (int, float)):
                            self._mlflow.log_metric(k, float(v))

                    # 3. Log tags
                    merged_tags = {
                        "model_name": clean_model_name,
                        "stage": stage,
                        "is_champion": str(is_champion),
                        "registered_at": datetime.now(timezone.utc).isoformat(),
                        **(tags or {}),
                    }
                    for k, v in merged_tags.items():
                        self._mlflow.set_tag(k, str(v))

                    # 4. Log model artifact & register in Model Registry
                    if model_obj is not None:
                        try:
                            self._mlflow.sklearn.log_model(
                                sk_model=model_obj,
                                artifact_path="model",
                                registered_model_name=clean_model_name,
                                serialization_format="cloudpickle",
                            )
                            # Query latest version from client
                            if self._client:
                                latest_versions = self._client.get_latest_versions(clean_model_name)
                                if latest_versions:
                                    version_number = int(latest_versions[-1].version)
                        except Exception as reg_exc:
                            logger.warning(f"MLflow model registration notice: {reg_exc}")

            except Exception as exc:
                logger.warning(f"MLflow run logging failed: {exc}")

        # Local fallback receipt
        run_data = {
            "run_id": run_id,
            "model_name": clean_model_name,
            "version": version_number,
            "stage": stage,
            "is_champion": is_champion,
            "params": params,
            "metrics": metrics,
            "tags": tags or {},
            "tracking_uri": redact_uri(self.tracking_uri),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        run_file = self.local_log_dir / f"{run_id}.json"
        with open(run_file, "w", encoding="utf-8") as f:
            json.dump(run_data, f, indent=2, default=str)
        try:
            persist(run_file)
        except StorageError as exc:  # the MLflow run itself is the record; the receipt is a fallback copy
            logger.warning(f"Could not store run receipt {run_file.name} durably: {exc}")

        return run_data

    def log_run(
        self,
        run_name: str,
        params: Dict[str, Any],
        metrics: Dict[str, float],
        tags: Optional[Dict[str, str]] = None,
    ) -> str:
        """Logs experiment run parameters and metrics, returning the generated run_id."""
        run_data = self.log_and_register_model(
            model_obj=None,
            model_name=run_name,
            params=params,
            metrics=metrics,
            tags=tags,
            is_champion=False,
        )
        return run_data["run_id"]

    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        """Retrieves details of a specific run by run_id."""
        # Check local files first for instant lookup
        local_file = ensure_local(self.local_log_dir / f"{run_id}.json")
        if local_file.exists():
            try:
                with open(local_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass

        # Check model history
        for run in self.get_model_history():
            if run.get("run_id") == run_id:
                return run

        return None

    def get_model_history(
        self,
        model_name: Optional[str] = None,
        project_id: Optional[str] = None,
        owner_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieves full historical timeline of all registered models and versions scoped to project/owner."""
        history: List[Dict[str, Any]] = []

        # 1. Query MLflow Client if active
        if self._client is not None and self._mlflow is not None:
            try:
                exp = self._mlflow.get_experiment_by_name(self.experiment_name)
                if exp:
                    runs = self._client.search_runs(experiment_ids=[exp.experiment_id], max_results=50)
                    for r in runs:
                        m_name = r.data.tags.get("model_name") or r.info.run_name or "Model"
                        run_proj_id = r.data.tags.get("project_id")
                        run_owner_id = r.data.tags.get("owner_id")

                        if model_name and model_name.lower() not in m_name.lower():
                            continue
                        if project_id and (not run_proj_id or str(run_proj_id) != str(project_id)):
                            continue
                        if owner_id and (not run_owner_id or str(run_owner_id) != str(owner_id)):
                            continue

                        is_champ = r.data.tags.get("is_champion", "false").lower() == "true"
                        history.append({
                            "run_id": r.info.run_id,
                            "model_name": m_name,
                            "stage": r.data.tags.get("stage", "Candidate (Historical)"),
                            "is_champion": is_champ,
                            "metrics": {k: round(v, 4) for k, v in r.data.metrics.items()},
                            "params": r.data.params,
                            "created_at": datetime.fromtimestamp(r.info.start_time / 1000, tz=timezone.utc).isoformat(),
                            "artifact_uri": r.info.artifact_uri,
                            "status": r.info.status,
                            "project_id": run_proj_id,
                        })
            except Exception as exc:
                logger.warning(f"Failed to query MLflow runs: {exc}")

        # 2. Merge local files
        if self.local_log_dir.exists():
            existing_ids = {h.get("run_id") for h in history}
            for p in self.local_log_dir.glob("*.json"):
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        if data.get("run_id") not in existing_ids:
                            m_name = data.get("model_name", "")
                            run_proj_id = data.get("tags", {}).get("project_id") or data.get("project_id")
                            run_owner_id = data.get("tags", {}).get("owner_id") or data.get("owner_id")

                            if model_name and model_name.lower() not in m_name.lower():
                                continue
                            if project_id and (not run_proj_id or str(run_proj_id) != str(project_id)):
                                continue
                            if owner_id and (not run_owner_id or str(run_owner_id) != str(owner_id)):
                                continue

                            history.append(data)
                            existing_ids.add(data.get("run_id"))
                except Exception:
                    pass

        # Sort descending by creation timestamp
        history.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return history


# Global tracker singleton
mlflow_tracker = MLflowTracker()
