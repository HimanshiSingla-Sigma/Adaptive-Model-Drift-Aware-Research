"""MLflow Experiment Tracking and Model Registry Integration."""

from __future__ import annotations
import json
import os
from pathlib import Path
from typing import Dict, Any, Optional


class MLflowTracker:
    """Manages MLflow experiment logging with local artifact preservation fallback."""

    def __init__(self, experiment_name: str = "AMDA_Adaptive_MLOps", tracking_uri: Optional[str] = None):
        self.experiment_name = experiment_name
        self.tracking_uri = tracking_uri or os.environ.get("MLFLOW_TRACKING_URI", "file:./mlruns")
        self.local_log_dir = Path("artifacts/mlflow_local")
        self.local_log_dir.mkdir(parents=True, exist_ok=True)
        self._mlflow = None
        self._init_mlflow()

    def _init_mlflow(self) -> None:
        try:
            import mlflow  # type: ignore
            mlflow.set_tracking_uri(self.tracking_uri)
            mlflow.set_experiment(self.experiment_name)
            self._mlflow = mlflow
        except Exception:
            self._mlflow = None

    def log_run(
        self,
        run_name: str,
        params: Dict[str, Any],
        metrics: Dict[str, float],
        tags: Optional[Dict[str, str]] = None,
        artifact_paths: Optional[Dict[str, str]] = None,
    ) -> str:
        """Logs an experimental run, returning the run ID."""
        run_id = f"run_{run_name}_{os.urandom(4).hex()}"

        # 1. Primary MLflow logging if available
        if self._mlflow is not None:
            try:
                with self._mlflow.start_run(run_name=run_name) as run:
                    run_id = run.info.run_id
                    for k, v in params.items():
                        self._mlflow.log_param(k, v)
                    for k, v in metrics.items():
                        self._mlflow.log_metric(k, v)
                    if tags:
                        for k, v in tags.items():
                            self._mlflow.set_tag(k, v)
                    if artifact_paths:
                        for name, path in artifact_paths.items():
                            if Path(path).exists():
                                self._mlflow.log_artifact(path)
            except Exception:
                pass

        # 2. Local fallback persistence (guarantees runs are never lost)
        run_data = {
            "run_id": run_id,
            "run_name": run_name,
            "experiment_name": self.experiment_name,
            "params": params,
            "metrics": metrics,
            "tags": tags or {},
            "artifact_paths": artifact_paths or {},
        }
        run_file = self.local_log_dir / f"{run_id}.json"
        with open(run_file, "w", encoding="utf-8") as f:
            json.dump(run_data, f, indent=2, default=str)

        return run_id

    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        """Retrieves a logged run by run ID."""
        local_file = self.local_log_dir / f"{run_id}.json"
        if local_file.exists():
            with open(local_file, "r", encoding="utf-8") as f:
                return json.load(f)
        return None
