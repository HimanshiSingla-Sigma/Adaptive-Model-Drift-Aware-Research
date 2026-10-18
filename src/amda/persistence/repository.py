"""AMDA Application Persistence Repository with dual Supabase/Local engine."""

from __future__ import annotations
import uuid
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone

from .client import get_supabase_client, _LOCAL_STORE, get_persistence_mode

logger = logging.getLogger("amda.persistence.repository")


class AMDARepository:
    """Unified repository routing operations between Supabase Cloud and local store."""

    def __init__(self):
        self.client = get_supabase_client()
        self.local = _LOCAL_STORE
        self.mode = get_persistence_mode()

    # -------------------------------------------------------------
    # Generic Helpers
    # -------------------------------------------------------------

    def insert(self, table: str, data: Dict[str, Any]) -> Dict[str, Any]:
        if self.client is not None:
            try:
                res = self.client.table(table).insert(data).execute()
                if res.data:
                    return res.data[0]
            except Exception as exc:
                logger.warning(f"Supabase insert on '{table}' failed: {exc}. Using local store.")
        return self.local.insert(table, data)

    def select(self, table: str, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        if self.client is not None:
            try:
                query = self.client.table(table).select("*")
                if filters:
                    for k, v in filters.items():
                        query = query.eq(k, v)
                res = query.execute()
                return res.data or []
            except Exception as exc:
                logger.warning(f"Supabase select on '{table}' failed: {exc}. Using local store.")
        return self.local.select(table, filters)

    def get_by_id(self, table: str, record_id: str) -> Optional[Dict[str, Any]]:
        results = self.select(table, filters={"id": record_id})
        return results[0] if results else None

    def update(self, table: str, record_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if self.client is not None:
            try:
                res = self.client.table(table).update(updates).eq("id", record_id).execute()
                if res.data:
                    return res.data[0]
            except Exception as exc:
                logger.warning(f"Supabase update on '{table}' failed: {exc}. Using local store.")
        return self.local.update(table, record_id, updates)

    # -------------------------------------------------------------
    # Domain-Specific Methods
    # -------------------------------------------------------------

    # 1. Projects
    def create_project(self, name: str, description: Optional[str] = None) -> Dict[str, Any]:
        slug = name.lower().replace(" ", "-").replace("_", "-")
        record = {
            "name": name,
            "slug": slug,
            "description": description or "",
            "is_active": True,
        }
        return self.insert("projects", record)

    def list_projects(self) -> List[Dict[str, Any]]:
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
        model_type: str,
        storage_path: str,
        metrics: Dict[str, Any],
        is_champion: bool = False,
    ) -> Dict[str, Any]:
        record = {
            "model_id": model_id,
            "version_number": version_number,
            "model_type": model_type,
            "storage_path": storage_path,
            "metrics": metrics,
            "is_champion": is_champion,
            "status": "active" if is_champion else "candidate",
        }
        return self.insert("model_versions", record)

    def get_champion_model(self, model_id: str) -> Optional[Dict[str, Any]]:
        champions = self.select("model_versions", filters={"model_id": model_id, "is_champion": True})
        return champions[0] if champions else None

    # 4. Monitoring & Drift
    def store_monitoring_window(
        self,
        model_version_id: str,
        window_type: str,
        sample_count: int,
        start_idx: int,
        end_idx: int,
    ) -> Dict[str, Any]:
        record = {
            "model_version_id": model_version_id,
            "window_type": window_type,
            "sample_count": sample_count,
            "start_index": start_idx,
            "end_index": end_idx,
        }
        return self.insert("monitoring_windows", record)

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

    # 5. Policy Decisions
    def store_policy_decision(
        self,
        window_id: str,
        policy_variant: str,
        selected_action: str,
        decision_reason: str,
        utility_scores: Dict[str, float],
        feasible_actions: List[str],
        evidence_snapshot: Dict[str, Any],
    ) -> Dict[str, Any]:
        record = {
            "window_id": window_id,
            "policy_variant": policy_variant,
            "selected_action": selected_action,
            "decision_reason": decision_reason,
            "utility_scores": utility_scores,
            "feasible_actions": feasible_actions,
            "evidence_snapshot": evidence_snapshot,
        }
        return self.insert("policy_decisions", record)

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


# Global repository singleton
repo = AMDARepository()
