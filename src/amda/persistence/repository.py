"""AMDA Application Persistence Repository with dual Supabase/Local engine."""

from __future__ import annotations
import os
import uuid
import logging
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, timezone

from .client import get_supabase_client, _LOCAL_STORE, get_persistence_mode

logger = logging.getLogger("amda.persistence.repository")


class PersistenceError(RuntimeError):
    """Raised when the configured durable backend rejects or cannot serve an operation.

    In supabase_cloud mode AMDA no longer silently diverts records to process memory,
    which previously caused split-brain state that vanished on restart.
    """


def _local_fallback_allowed() -> bool:
    """Explicit opt-in to the legacy behaviour of falling back to process memory."""
    return (os.getenv("AMDA_ALLOW_LOCAL_FALLBACK") or "").strip().lower() in ("1", "true", "yes")


class ChampionSwapError(RuntimeError):
    """Base exception for champion swap mutations."""
    pass


class ChampionSwapClientError(ChampionSwapError):
    """Pre-request argument, self-swap, or precondition validation error."""
    pass


class ChampionSwapDatabaseError(ChampionSwapError):
    """Explicit database or PostgREST rejection (CAS mismatch, invariant violation, constraint error)."""

    def __init__(
        self,
        message: str,
        code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.code = code
        self.details = details or {}


class ChampionSwapConnectionError(ChampionSwapError):
    """Transport failure occurring before transaction request could be processed by the database."""
    pass


class ChampionSwapUncertainCommitError(ChampionSwapError):
    """Timeout or transport termination while awaiting response; commit status is unknown."""

    def __init__(
        self,
        message: str,
        project_id: str,
        candidate_id: str,
        idempotency_key: Optional[str] = None,
    ):
        super().__init__(message)
        self.project_id = project_id
        self.candidate_id = candidate_id
        self.idempotency_key = idempotency_key


class AMDARepository:
    """Unified repository routing operations between Supabase Cloud and local store."""

    def __init__(self, mode: Optional[str] = None):
        self.mode = mode or get_persistence_mode()
        self.client = None if self.mode == "local_memory" else get_supabase_client()
        self.local = _LOCAL_STORE
        if self.mode != "local_memory" and self.client is None:
            logger.error("Persistence mode is '%s' but the Supabase client is unavailable.", self.mode)

    def _durable_failure(self, operation: str, table: str, exc: Optional[BaseException] = None) -> None:
        """Handles a failed durable operation: raise, unless legacy local fallback is explicitly enabled."""
        detail = f"Supabase {operation} on '{table}' failed" + (f": {exc}" if exc else " (no rows returned)")
        if _local_fallback_allowed():
            logger.warning(f"{detail}. AMDA_ALLOW_LOCAL_FALLBACK is set: using process-local store.")
            return
        logger.error(detail)
        raise PersistenceError(detail) from exc

    def _require_backend(self, operation: str, table: str) -> bool:
        """Returns True when the local store should serve the operation."""
        if self.mode == "local_memory":
            return True
        if self.client is None:
            self._durable_failure(operation, table, RuntimeError("Supabase client unavailable"))
            return True
        return False

    # -------------------------------------------------------------
    # Generic Helpers
    # -------------------------------------------------------------

    def insert(self, table: str, data: Dict[str, Any]) -> Dict[str, Any]:
        if not self._require_backend("insert", table):
            try:
                res = self.client.table(table).insert(data).execute()
            except Exception as exc:
                self._durable_failure("insert", table, exc)
            else:
                if res.data:
                    return res.data[0]
                self._durable_failure("insert", table)
        return self.local.insert(table, data)

    def select(self, table: str, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        if not self._require_backend("select", table):
            try:
                query = self.client.table(table).select("*")
                if filters:
                    for k, v in filters.items():
                        query = query.eq(k, v)
                res = query.execute()
                return res.data or []
            except Exception as exc:
                self._durable_failure("select", table, exc)
        return self.local.select(table, filters)

    def get_by_id(self, table: str, record_id: str) -> Optional[Dict[str, Any]]:
        results = self.select(table, filters={"id": record_id})
        return results[0] if results else None

    def update(self, table: str, record_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not self._require_backend("update", table):
            try:
                res = self.client.table(table).update(updates).eq("id", record_id).execute()
            except Exception as exc:
                self._durable_failure("update", table, exc)
            else:
                # No matching row is a legitimate "not found" result, not a backend failure
                return res.data[0] if res.data else None
        return self.local.update(table, record_id, updates)

    def delete(self, table: str, record_id: str) -> bool:
        if not self._require_backend("delete", table):
            try:
                res = self.client.table(table).delete().eq("id", record_id).execute()
            except Exception as exc:
                self._durable_failure("delete", table, exc)
            else:
                return bool(res.data)
        return self.local.delete(table, record_id)

    # -------------------------------------------------------------
    # Domain-Specific Methods
    # -------------------------------------------------------------

    # 1. Projects
    def create_project(
        self,
        name: str,
        description: Optional[str] = None,
        owner_id: Optional[str] = None,
        lifecycle_status: str = "CREATED",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        slug = name.lower().replace(" ", "-").replace("_", "-")
        record = {
            "name": name,
            "slug": slug,
            "description": description or "",
            "is_active": True,
            "lifecycle_status": lifecycle_status,
            "metadata": metadata or {},
        }
        if owner_id:
            record["owner_id"] = str(owner_id)
        return self.insert("projects", record)

    def update_project_lifecycle(
        self,
        project_id: str,
        status: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        updates: Dict[str, Any] = {"lifecycle_status": status}
        if metadata:
            existing = self.get_by_id("projects", project_id)
            existing_meta = existing.get("metadata", {}) if existing else {}
            existing_meta.update(metadata)
            updates["metadata"] = existing_meta
        return self.update("projects", project_id, updates)

    def list_projects(self, owner_id: Optional[str] = None) -> List[Dict[str, Any]]:
        if owner_id:
            return self.select("projects", filters={"owner_id": str(owner_id)})
        return self.select("projects")

    # 2. Datasets
    def register_dataset(self, project_id: str, name: str, task_type: str, target_column: str) -> Dict[str, Any]:
        record = {
            "project_id": project_id,
            "name": name,
            "slug": name.lower().replace(" ", "-"),
            "task_type": task_type,
            "target_column": target_column,
        }
        return self.insert("datasets", record)

    def create_dataset_version(
        self,
        dataset_id: str,
        version_number: int,
        row_count: int,
        column_count: int,
        sha256_hash: str,
        storage_path: str,
        feature_names: List[str],
    ) -> Dict[str, Any]:
        record = {
            "dataset_id": dataset_id,
            "version_number": version_number,
            "row_count": row_count,
            "column_count": column_count,
            "sha256_hash": sha256_hash,
            "storage_path": storage_path,
            "schema_json": {"features": feature_names},
        }
        return self.insert("dataset_versions", record)

    # 3. Models
    def register_model(self, project_id: str, dataset_id: str, name: str, task_type: str) -> Dict[str, Any]:
        record = {
            "project_id": project_id,
            "dataset_id": dataset_id,
            "name": name,
            "slug": name.lower().replace(" ", "-"),
            "task_type": task_type,
        }
        return self.insert("models", record)

    def create_model_version(
        self,
        model_id: str,
        version_number: int,
        model_type: Optional[str] = None,
        storage_path: Optional[str] = None,
        metrics: Optional[Dict[str, Any]] = None,
        is_champion: bool = False,
        algorithm: Optional[str] = None,
        hyperparameters: Optional[Dict[str, Any]] = None,
        dataset_version_id: Optional[str] = None,
        status: Optional[str] = None,
        preprocessor_artifact_hash: Optional[str] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        effective_type = model_type or algorithm or "unknown"
        # Determine project_id from model if not explicitly provided
        proj_id = kwargs.get("project_id")
        if not proj_id:
            parent_model = self.get_by_id("models", str(model_id))
            if parent_model:
                proj_id = parent_model.get("project_id")

        record = {
            "model_id": model_id,
            "project_id": str(proj_id) if proj_id else None,
            "version_number": version_number,
            "model_type": effective_type,
            "algorithm": algorithm or effective_type,
            "storage_path": storage_path,
            "metrics": metrics or {},
            "is_champion": is_champion,
            "status": status or ("active" if is_champion else "candidate"),
        }
        if hyperparameters:
            record["hyperparameters"] = hyperparameters
        if dataset_version_id:
            record["dataset_version_id"] = dataset_version_id
        if preprocessor_artifact_hash:
            record["preprocessor_artifact_hash"] = preprocessor_artifact_hash
        record.update(kwargs)
        return self.insert("model_versions", record)

    def create_bootstrap_champion_version(self, project_id: str, **mv_kwargs: Any) -> Dict[str, Any]:
        """Atomically registers a project's FIRST champion (decision U10).

        Succeeds only if the project has no champion. Local mode serializes the check-and-insert on the
        store lock; Postgres enforces it with the partial unique index uq_one_champion_per_project, so a
        concurrent bootstrap cannot create a second champion and no existing champion is ever demoted here.
        """
        mv_kwargs.update(is_champion=True, status="active", project_id=str(project_id))
        if self._require_backend("bootstrap champion insert", "model_versions"):
            with self.local._lock:
                if self.local.select("model_versions", {"project_id": str(project_id), "is_champion": True}):
                    raise ChampionSwapClientError(f"PROJECT_ALREADY_HAS_CHAMPION: project '{project_id}'.")
                return self.create_model_version(**mv_kwargs)
        try:
            return self.create_model_version(**mv_kwargs)
        except PersistenceError as exc:
            text = str(exc).lower()
            if "uq_one_champion_per_project" in text or "duplicate key" in text:
                raise ChampionSwapClientError(f"PROJECT_ALREADY_HAS_CHAMPION: project '{project_id}'.") from exc
            raise

    def get_champion_model(self, model_id: str) -> Optional[Dict[str, Any]]:
        champions = self.select("model_versions", filters={"model_id": model_id, "is_champion": True})
        return champions[0] if champions else None

    # 4. Monitoring & Drift
    def store_monitoring_window(
        self,
        model_version_id: Optional[str],
        window_type: str,
        sample_count: int,
        start_idx: int = 0,
        end_idx: int = 0,
        project_id: Optional[str] = None,
        summary_stats: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        record = {
            "model_version_id": model_version_id,
            "window_type": window_type,
            "sample_count": sample_count,
            "start_index": start_idx,
            "end_index": end_idx,
            "summary_stats": summary_stats or {},
        }
        if project_id:
            record["project_id"] = str(project_id)
        return self.insert("monitoring_windows", record)

    # 4b. Reference State Contract
    def store_reference_state(
        self,
        project_id: str,
        target_column: str,
        feature_schema: Dict[str, Any],
        summary_stats: Dict[str, Any],
        model_version_id: Optional[str] = None,
        model_id: Optional[str] = None,
        dataset_id: Optional[str] = None,
        dataset_version_id: Optional[str] = None,
        task_type: str = "binary_classification",
        preprocessor_path: Optional[str] = None,
        model_artifact_path: Optional[str] = None,
        sample_count: int = 0,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        record = {
            "project_id": str(project_id),
            "model_version_id": str(model_version_id) if model_version_id else None,
            "model_id": str(model_id) if model_id else None,
            "dataset_id": str(dataset_id) if dataset_id else None,
            "dataset_version_id": str(dataset_version_id) if dataset_version_id else None,
            "target_column": target_column,
            "task_type": task_type,
            "feature_schema": feature_schema,
            "summary_stats": summary_stats,
            "preprocessor_path": preprocessor_path,
            "model_artifact_path": model_artifact_path,
            "sample_count": sample_count,
            "metadata": metadata or {},
        }
        return self.insert("reference_states", record)

    def get_reference_state(
        self,
        project_id: str,
        model_version_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        filters: Dict[str, Any] = {"project_id": str(project_id)}
        if model_version_id:
            filters["model_version_id"] = str(model_version_id)
        records = self.select("reference_states", filters=filters)
        return records[-1] if records else None

    def store_drift_report(
        self,
        reference_window_id: str,
        current_window_id: str,
        aggregate_severity: float,
        severity_category: str,
        top_drifting_features: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        record = {
            "reference_window_id": reference_window_id,
            "current_window_id": current_window_id,
            "aggregate_severity": aggregate_severity,
            "severity_category": severity_category,
            "top_drifting_features": top_drifting_features,
        }
        return self.insert("drift_reports", record)

    def store_feature_drift_score(
        self,
        drift_report_id: str,
        feature_name: str,
        ks_statistic: Optional[float] = None,
        ks_p_value: Optional[float] = None,
        wasserstein_distance: Optional[float] = None,
        jensen_shannon_divergence: Optional[float] = None,
        population_stability_index: Optional[float] = None,
        is_drift_detected: bool = False,
    ) -> Dict[str, Any]:
        record = {
            "drift_report_id": str(drift_report_id),
            "feature_name": feature_name,
            "ks_statistic": ks_statistic if ks_statistic is not None else 0.0,
            "ks_p_value": ks_p_value if ks_p_value is not None else 1.0,
            "wasserstein_distance": wasserstein_distance if wasserstein_distance is not None else 0.0,
            "jensen_shannon_divergence": jensen_shannon_divergence if jensen_shannon_divergence is not None else 0.0,
            "population_stability_index": population_stability_index if population_stability_index is not None else 0.0,
            "is_drift_detected": is_drift_detected,
        }
        return self.insert("feature_drift_scores", record)

    def store_performance_report(
        self,
        monitoring_window_id: Optional[str],
        model_version_id: Optional[str],
        macro_f1: Optional[float] = None,
        accuracy: Optional[float] = None,
        roc_auc: Optional[float] = None,
        precision: Optional[float] = None,
        recall: Optional[float] = None,
        performance_degradation: float = 0.0,
        labels_available: bool = True,
    ) -> Dict[str, Any]:
        record = {
            "monitoring_window_id": str(monitoring_window_id) if monitoring_window_id else None,
            "model_version_id": str(model_version_id) if model_version_id else None,
            "macro_f1": macro_f1,
            "accuracy": accuracy,
            "roc_auc": roc_auc,
            "precision": precision,
            "recall": recall,
            "performance_degradation": performance_degradation,
            "labels_available": labels_available,
        }
        return self.insert("performance_reports", record)

    def store_monitoring_run(
        self,
        project_id: str,
        user_id: Optional[str] = None,
        monitoring_dataset_id: Optional[str] = None,
        monitoring_dataset_version_id: Optional[str] = None,
        reference_state_id: Optional[str] = None,
        model_id: Optional[str] = None,
        model_version_id: Optional[str] = None,
        reference_window_id: Optional[str] = None,
        current_window_id: Optional[str] = None,
        drift_report_id: Optional[str] = None,
        status: str = "COMPLETED",
        sample_count: int = 0,
        drift_summary: Optional[Dict[str, Any]] = None,
        feature_metrics: Optional[Dict[str, Any]] = None,
        performance_metrics: Optional[Dict[str, Any]] = None,
        labels_available: bool = False,
        calculation_config: Optional[Dict[str, Any]] = None,
        error_message: Optional[str] = None,
        run_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        record = {
            "id": run_id or str(uuid.uuid4()),
            "project_id": str(project_id),
            "user_id": str(user_id) if user_id else None,
            "monitoring_dataset_id": str(monitoring_dataset_id) if monitoring_dataset_id else None,
            "monitoring_dataset_version_id": str(monitoring_dataset_version_id) if monitoring_dataset_version_id else None,
            "reference_state_id": str(reference_state_id) if reference_state_id else None,
            "model_id": str(model_id) if model_id else None,
            "model_version_id": str(model_version_id) if model_version_id else None,
            "reference_window_id": str(reference_window_id) if reference_window_id else None,
            "current_window_id": str(current_window_id) if current_window_id else None,
            "drift_report_id": str(drift_report_id) if drift_report_id else None,
            "status": status,
            "sample_count": sample_count,
            "drift_summary": drift_summary or {},
            "feature_metrics": feature_metrics or {},
            "performance_metrics": performance_metrics or {},
            "labels_available": labels_available,
            "calculation_config": calculation_config or {},
            "error_message": error_message,
        }
        return self.insert("monitoring_runs", record)

    def get_monitoring_runs(self, project_id: str) -> List[Dict[str, Any]]:
        return self.select("monitoring_runs", filters={"project_id": str(project_id)})

    def get_monitoring_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        return self.get_by_id("monitoring_runs", run_id)

    def get_champion_model_version(self, project_id: str) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
        """Returns tuple of (model_record, model_version_record) for active champion in project."""
        models = self.select("models", filters={"project_id": str(project_id)})
        for m in models:
            m_id = str(m["id"])
            mvs = self.select("model_versions", filters={"model_id": m_id, "is_champion": True})
            if mvs:
                return m, mvs[0]
        return None

    # 5. Policy Decisions
    def store_policy_decision(
        self,
        window_id: Optional[str],
        policy_variant: str,
        selected_action: str,
        decision_reason: str,
        utility_scores: Dict[str, float],
        feasible_actions: List[str],
        evidence_snapshot: Dict[str, Any],
        project_id: Optional[str] = None,
        user_id: Optional[str] = None,
        monitoring_run_id: Optional[str] = None,
        model_id: Optional[str] = None,
        model_version_id: Optional[str] = None,
        reference_state_id: Optional[str] = None,
        reason_codes: Optional[List[str]] = None,
        execution_status: str = "NOT_EXECUTED",
        evidence_fingerprint: Optional[str] = None,
        decision_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        # Idempotency safeguard: return existing record if project and fingerprint match
        if project_id and evidence_fingerprint:
            existing = self.get_policy_decision_by_fingerprint(str(project_id), evidence_fingerprint)
            if existing:
                return existing

        record = {
            "id": decision_id or str(uuid.uuid4()),
            "window_id": str(window_id) if window_id else None,
            "policy_variant": policy_variant,
            "selected_action": selected_action,
            "decision_reason": decision_reason,
            "utility_scores": utility_scores,
            "feasible_actions": feasible_actions,
            "evidence_snapshot": evidence_snapshot,
            "reason_codes": reason_codes or [],
            "execution_status": execution_status,
            "evidence_fingerprint": evidence_fingerprint,
        }
        if project_id:
            record["project_id"] = str(project_id)
        if user_id:
            record["user_id"] = str(user_id)
        if monitoring_run_id:
            record["monitoring_run_id"] = str(monitoring_run_id)
        if model_id:
            record["model_id"] = str(model_id)
        if model_version_id:
            record["model_version_id"] = str(model_version_id)
        if reference_state_id:
            record["reference_state_id"] = str(reference_state_id)

        return self.insert("policy_decisions", record)

    def get_policy_decisions(self, project_id: str) -> List[Dict[str, Any]]:
        return self.select("policy_decisions", filters={"project_id": str(project_id)})

    def get_policy_decision_by_fingerprint(self, project_id: str, fingerprint: str) -> Optional[Dict[str, Any]]:
        records = self.select("policy_decisions", filters={"project_id": str(project_id), "evidence_fingerprint": fingerprint})
        return records[0] if records else None

    # 6. Workflow Runs & Audit
    def store_workflow_run(
        self,
        run_id: str,
        project_id: str,
        model_name: str,
        status: str,
        state_snapshot: Dict[str, Any],
    ) -> Dict[str, Any]:
        record = {
            "id": run_id,
            "project_id": project_id,
            "model_name": model_name,
            "status": status,
            "state_snapshot": state_snapshot,
        }
        return self.insert("workflow_runs", record)

    # 7. Adaptation Executions, Candidate Validations, and Audit Events (Stage 4.2)
    def create_adaptation_execution(
        self,
        project_id: str,
        decision_id: str,
        action_type: str,
        status: str = "PENDING_APPROVAL",
        idempotency_key: Optional[str] = None,
        evidence_fingerprint: Optional[str] = None,
        source_champion_version_id: Optional[str] = None,
        dataset_version_id: Optional[str] = None,
        approved_by: Optional[str] = None,
        approved_at: Optional[str] = None,
        rejection_reason: Optional[str] = None,
        execution_metrics: Optional[Dict[str, Any]] = None,
        error_details: Optional[str] = None,
        execution_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Creates or idempotently retrieves an adaptation execution job."""
        if idempotency_key:
            existing = self.get_adaptation_execution_by_idempotency_key(idempotency_key)
            if existing:
                return existing

        now_iso = datetime.now(timezone.utc).isoformat()
        rec_id = execution_id or str(uuid.uuid4())
        record = {
            "id": rec_id,
            "project_id": str(project_id),
            "decision_id": str(decision_id),
            "action_type": action_type,
            "status": status,
            "idempotency_key": idempotency_key,
            "evidence_fingerprint": evidence_fingerprint,
            "source_champion_version_id": str(source_champion_version_id) if source_champion_version_id else None,
            "candidate_model_version_id": None,
            "dataset_version_id": str(dataset_version_id) if dataset_version_id else None,
            "approved_by": str(approved_by) if approved_by else None,
            "approved_at": approved_at,
            "rejection_reason": rejection_reason,
            "execution_metrics": execution_metrics or {},
            "error_details": error_details,
            "execution_duration_ms": 0.0,
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        return self.insert("adaptation_executions", record)

    def get_adaptation_execution(self, execution_id: str) -> Optional[Dict[str, Any]]:
        return self.get_by_id("adaptation_executions", execution_id)

    def get_adaptation_execution_by_idempotency_key(self, idempotency_key: str) -> Optional[Dict[str, Any]]:
        records = self.select("adaptation_executions", filters={"idempotency_key": idempotency_key})
        return records[0] if records else None

    def update_adaptation_execution(self, execution_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        updates["updated_at"] = datetime.now(timezone.utc).isoformat()
        return self.update("adaptation_executions", execution_id, updates)

    def atomic_transition_adaptation_execution_status(
        self,
        execution_id: str,
        expected_prior_status: str,
        new_status: str,
        additional_updates: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Atomically transitions status only if current status matches expected_prior_status.

        Guarantees database-level optimistic concurrency protection against race conditions.
        """
        updates = dict(additional_updates or {})
        updates["status"] = new_status
        updates["updated_at"] = datetime.now(timezone.utc).isoformat()

        if not self._require_backend("conditional update", "adaptation_executions"):
            try:
                res = (
                    self.client.table("adaptation_executions")
                    .update(updates)
                    .eq("id", execution_id)
                    .eq("status", expected_prior_status)
                    .execute()
                )
            except Exception as exc:
                self._durable_failure("conditional update", "adaptation_executions", exc)
            else:
                return res.data[0] if res.data else None

        return self.local.conditional_update(
            "adaptation_executions",
            record_id=execution_id,
            expected_status=expected_prior_status,
            updates=updates,
            status_column="status",
        )

    def list_adaptation_executions(self, project_id: str) -> List[Dict[str, Any]]:
        return self.select("adaptation_executions", filters={"project_id": str(project_id)})

    def store_candidate_validation(
        self,
        execution_id: str,
        candidate_model_version_id: str,
        baseline_model_version_id: str,
        candidate_score: float,
        incumbent_score: float,
        gain: float,
        passed: bool,
        margin_threshold: float = 0.0100,
        rejection_reasons: Optional[List[str]] = None,
        candidate_metrics: Optional[Dict[str, Any]] = None,
        baseline_metrics: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Records validation results comparing candidate against baseline champion."""
        cand_metrics = candidate_metrics or {}
        base_metrics = baseline_metrics or {}
        policy_ver = (
            base_metrics.get("evaluation_policy_version")
            or cand_metrics.get("evaluation_policy_version")
            or None
        )
        content_hash = (
            base_metrics.get("policy_content_hash")
            or cand_metrics.get("policy_content_hash")
            or None
        )
        record = {
            "id": str(uuid.uuid4()),
            "execution_id": str(execution_id),
            "adaptation_execution_id": str(execution_id),
            "candidate_model_version_id": str(candidate_model_version_id),
            "baseline_model_version_id": str(baseline_model_version_id),
            "candidate_score": candidate_score,
            "incumbent_score": incumbent_score,
            "gain": gain,
            "margin_threshold": margin_threshold,
            "passed": passed,
            "rejection_reasons": rejection_reasons or [],
            "candidate_metrics": cand_metrics,
            "baseline_metrics": base_metrics,
            "policy_version": policy_ver,
            "policy_content_hash": content_hash,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        return self.insert("candidate_validations", record)

    def get_candidate_validations(self, execution_id: str) -> List[Dict[str, Any]]:
        return self.select("candidate_validations", filters={"execution_id": str(execution_id)})

    def store_adaptation_audit_event(
        self,
        execution_id: str,
        project_id: str,
        event_type: str,
        performed_by: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Appends an immutable audit event for an execution lifecycle change."""
        record = {
            "id": str(uuid.uuid4()),
            "execution_id": str(execution_id),
            "project_id": str(project_id),
            "event_type": event_type,
            "performed_by": str(performed_by) if performed_by else None,
            "payload": payload or {},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        return self.insert("adaptation_audit_events", record)

    def list_adaptation_audit_events(self, execution_id: str) -> List[Dict[str, Any]]:
        return self.select("adaptation_audit_events", filters={"execution_id": str(execution_id)})

    # 8. Champion Promotion & Rollback Lifecycle (Stage 4.3 & 4.3.4)
    def atomic_swap_champion(
        self,
        project_id: str,
        expected_prior_champion_id: str,
        target_candidate_id: str,
        action_type: str = "PROMOTION",
        reason: str = "",
        promoted_by: Optional[str] = None,
        evidence_fingerprint: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
    ) -> Optional[Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]]:
        """Atomically swaps champion status and creates promotion audit in one PostgreSQL transaction.

        Guarantees:
        1. Exact-one champion per project invariant (uq_one_champion_per_project).
        2. Optimistic concurrency check (CAS on expected_prior_champion_id).
        3. Project row-level serialization lock.
        4. Target candidate eligibility (must not be rejected, must belong to project).
        5. Self-swap rejection (target != incumbent).
        6. Atomic insertion of champion_promotions record in the same transaction.
        7. Idempotency key replay protection.
        """
        # 1. Explicit local backend selection
        if self._require_backend("champion swap", "model_versions"):
            return self.local.atomic_swap_champion(
                project_id=str(project_id),
                expected_prior_champion_id=str(expected_prior_champion_id),
                target_candidate_id=str(target_candidate_id),
                action_type=action_type,
                reason=reason,
                promoted_by=promoted_by,
                evidence_fingerprint=evidence_fingerprint,
                metadata=metadata,
                idempotency_key=idempotency_key,
            )

        # 2. Cloud / PostgreSQL Execution
        # Pre-flight client validations: Definite failure before sending request
        if not project_id or not str(project_id).strip():
            raise ChampionSwapClientError("p_project_id must not be empty.")
        if not expected_prior_champion_id or not str(expected_prior_champion_id).strip():
            raise ChampionSwapClientError("p_expected_current_champion_version_id must not be empty.")
        if not target_candidate_id or not str(target_candidate_id).strip():
            raise ChampionSwapClientError("p_candidate_model_version_id must not be empty.")
        if str(expected_prior_champion_id).strip() == str(target_candidate_id).strip():
            raise ChampionSwapClientError(
                f"Self-swap rejected: incumbent '{expected_prior_champion_id}' matches candidate '{target_candidate_id}'."
            )

        rpc_params = {
            "p_project_id": str(project_id),
            "p_candidate_model_version_id": str(target_candidate_id),
            "p_expected_current_champion_version_id": str(expected_prior_champion_id),
            "p_action_type": str(action_type),
            "p_reason": str(reason),
            "p_promoted_by": str(promoted_by) if promoted_by else None,
            "p_evidence_fingerprint": str(evidence_fingerprint) if evidence_fingerprint else None,
            "p_metadata": metadata or {},
            "p_idempotency_key": str(idempotency_key) if idempotency_key else None,
        }

        try:
            res = self.client.rpc("atomic_swap_champion_rpc", rpc_params).execute()
        except Exception as exc:
            # Classification of failure without local memory fallback (DEF-AUDIT-04)
            exc_name = type(exc).__name__
            exc_str = str(exc)

            is_api_error = "APIError" in exc_name or hasattr(exc, "code") or hasattr(exc, "details")
            is_timeout = (
                "Timeout" in exc_name
                or "Timeout" in exc_str
                or "ReadTimeout" in exc_name
                or "WriteTimeout" in exc_name
            )
            is_connect_error = (
                "ConnectError" in exc_name
                or "ConnectTimeout" in exc_name
                or "ConnectionRefused" in exc_str
                or "nodename nor servname" in exc_str
            )

            if is_api_error:
                err_msg = getattr(exc, "message", exc_str)
                err_code = getattr(exc, "code", None)
                err_details = getattr(exc, "details", None)
                raise ChampionSwapDatabaseError(
                    f"PostgreSQL swap RPC rejected: {err_msg}",
                    code=str(err_code) if err_code else None,
                    details=err_details if isinstance(err_details, dict) else {"raw": str(err_details)},
                ) from exc

            if is_timeout:
                raise ChampionSwapUncertainCommitError(
                    f"Champion swap timed out awaiting server response. Commit status is UNKNOWN. "
                    f"Do not retry blindly or mutate local state. Reconcile with idempotency key '{idempotency_key}'. Error: {exc_str}",
                    project_id=str(project_id),
                    candidate_id=str(target_candidate_id),
                    idempotency_key=str(idempotency_key) if idempotency_key else None,
                ) from exc

            if is_connect_error:
                raise ChampionSwapConnectionError(
                    f"Failed to connect to PostgreSQL database for champion swap: {exc_str}"
                ) from exc

            raise ChampionSwapDatabaseError(f"Champion swap RPC execution failed: {exc_str}") from exc

        if not res or not res.data:
            return None

        data = res.data
        if isinstance(data, dict) and data.get("status") in ("SUCCESS", "REPLAY"):
            promo_id = data.get("promotion_id")
            demoted_res = (
                self.client.table("model_versions")
                .select("*")
                .eq("id", expected_prior_champion_id)
                .execute()
            )
            promoted_res = (
                self.client.table("model_versions")
                .select("*")
                .eq("id", target_candidate_id)
                .execute()
            )
            promo_res = (
                self.client.table("champion_promotions")
                .select("*")
                .eq("id", promo_id)
                .execute()
            )
            demoted_rec = demoted_res.data[0] if demoted_res.data else {"id": expected_prior_champion_id, "is_champion": False}
            promoted_rec = promoted_res.data[0] if promoted_res.data else {"id": target_candidate_id, "is_champion": True}
            promo_rec = promo_res.data[0] if promo_res.data else data
            return demoted_rec, promoted_rec, promo_rec

        if isinstance(data, dict) and data.get("status") == "ERROR":
            raise ChampionSwapDatabaseError(
                f"PostgreSQL swap RPC reported error: {data.get('message', 'Unknown database error')}",
                code=data.get("code"),
                details=data,
            )

        return None

    def reconcile_swap_commit_status(
        self,
        project_id: str,
        target_candidate_id: str,
        idempotency_key: Optional[str] = None,
    ) -> Optional[Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]]:
        """Reconciles uncertain commit outcome by inspecting authoritative persistence state."""
        if self._require_backend("champion swap", "model_versions"):
            promos = self.local.select("champion_promotions", {"project_id": str(project_id)})
            matched_promo = None
            if idempotency_key:
                for p in promos:
                    if p.get("idempotency_key") == str(idempotency_key).strip():
                        matched_promo = p
                        break
            if not matched_promo:
                for p in promos:
                    if str(p.get("candidate_model_version_id")) == str(target_candidate_id) and p.get("status") == "APPLIED":
                        matched_promo = p
                        break
            if matched_promo:
                prior_id = matched_promo.get("prior_champion_version_id")
                prior_rec = self.local.get("model_versions", str(prior_id)) if prior_id else {}
                cand_rec = self.local.get("model_versions", str(target_candidate_id))
                if cand_rec and cand_rec.get("is_champion"):
                    return prior_rec or {}, cand_rec, matched_promo
            return None

        try:
            matched_promo = None
            if idempotency_key:
                res = (
                    self.client.table("champion_promotions")
                    .select("*")
                    .eq("project_id", str(project_id))
                    .eq("idempotency_key", str(idempotency_key).strip())
                    .execute()
                )
                if res.data:
                    matched_promo = res.data[0]
            if not matched_promo:
                res = (
                    self.client.table("champion_promotions")
                    .select("*")
                    .eq("project_id", str(project_id))
                    .eq("candidate_model_version_id", str(target_candidate_id))
                    .eq("status", "APPLIED")
                    .order("created_at", desc=True)
                    .limit(1)
                    .execute()
                )
                if res.data:
                    matched_promo = res.data[0]

            if matched_promo:
                prior_id = matched_promo.get("prior_champion_version_id")
                prior_res = (
                    self.client.table("model_versions")
                    .select("*")
                    .eq("id", prior_id)
                    .execute()
                    if prior_id
                    else None
                )
                cand_res = (
                    self.client.table("model_versions")
                    .select("*")
                    .eq("id", str(target_candidate_id))
                    .execute()
                )
                cand_rec = cand_res.data[0] if cand_res and cand_res.data else None
                prior_rec = prior_res.data[0] if prior_res and prior_res.data else {}
                if cand_rec and cand_rec.get("is_champion"):
                    return prior_rec, cand_rec, matched_promo
            return None
        except Exception as exc:
            logger.error(f"Authoritative reconciliation query failed: {exc}")
            raise

    # 9. Policy Approval Records (Stage 4.3.6 / DEF-AUDIT-03)
    def store_policy_approval(
        self,
        project_id: str,
        policy_version: str,
        policy_content_hash: str,
        approved_by: Optional[str] = None,
        status: str = "approved",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Stores structured policy approval record with exact content fingerprint."""
        now_iso = datetime.now(timezone.utc).isoformat()
        record = {
            "id": str(uuid.uuid4()),
            "project_id": str(project_id),
            "policy_version": str(policy_version).strip(),
            "policy_content_hash": str(policy_content_hash).strip(),
            "approved_by": str(approved_by) if approved_by else None,
            "status": status,
            "metadata": metadata or {},
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        return self.insert("policy_approvals", record)

    def get_policy_approval(
        self,
        project_id: str,
        policy_version: str,
        policy_content_hash: str,
        status: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Retrieves active or latest policy approval for exact project, version, and content hash."""
        filters = {
            "project_id": str(project_id),
            "policy_version": str(policy_version).strip(),
            "policy_content_hash": str(policy_content_hash).strip(),
        }
        if status:
            filters["status"] = status
        records = self.select("policy_approvals", filters=filters)
        return records[-1] if records else None

    def list_policy_approvals(self, project_id: str, status: Optional[str] = "approved") -> List[Dict[str, Any]]:
        filters = {"project_id": str(project_id)}
        if status:
            filters["status"] = status
        return self.select("policy_approvals", filters=filters)

    def revoke_policy_approval(
        self,
        project_id: str,
        policy_version: str,
        policy_content_hash: str,
        revoked_by: Optional[str] = None,
    ) -> bool:
        """Revokes an existing policy approval."""
        records = self.select(
            "policy_approvals",
            filters={
                "project_id": str(project_id),
                "policy_version": str(policy_version).strip(),
                "policy_content_hash": str(policy_content_hash).strip(),
                "status": "approved",
            },
        )
        if not records:
            return False
        for rec in records:
            rec_id = str(rec["id"])
            updates = {
                "status": "revoked",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            if revoked_by:
                meta = dict(rec.get("metadata") or {})
                meta["revoked_by"] = str(revoked_by)
                updates["metadata"] = meta
            self.update("policy_approvals", rec_id, updates)
        return True

    def store_champion_promotion(
        self,
        project_id: str,
        candidate_model_version_id: str,
        prior_champion_version_id: Optional[str],
        action_type: str,
        reason: str,
        promoted_by: Optional[str] = None,
        evidence_fingerprint: Optional[str] = None,
        status: str = "APPLIED",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Records an immutable champion promotion or rollback operation."""
        record = {
            "id": str(uuid.uuid4()),
            "project_id": str(project_id),
            "candidate_model_version_id": str(candidate_model_version_id),
            "prior_champion_version_id": str(prior_champion_version_id) if prior_champion_version_id else None,
            "action_type": action_type,
            "evidence_fingerprint": evidence_fingerprint,
            "promoted_by": str(promoted_by) if promoted_by else None,
            "reason": reason,
            "status": status,
            "metadata": metadata or {},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        return self.insert("champion_promotions", record)

    def list_champion_promotions(self, project_id: str) -> List[Dict[str, Any]]:
        return self.select("champion_promotions", filters={"project_id": str(project_id)})


# Global repository singleton
repo = AMDARepository()
