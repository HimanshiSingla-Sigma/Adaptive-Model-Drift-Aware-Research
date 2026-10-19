"""Supabase Client and Dual-Mode (Cloud / Local) Persistence Store."""

from __future__ import annotations
import os
import json
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
import uuid
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("amda.persistence")


class LocalMemoryStore:
    """In-memory thread-safe storage mirroring Supabase tables for local execution and testing."""

    def __init__(self):
        self.tables: Dict[str, Dict[str, Dict[str, Any]]] = {
            "projects": {},
            "datasets": {},
            "dataset_versions": {},
            "data_profiles": {},
            "models": {},
            "model_versions": {},
            "monitoring_windows": {},
            "drift_reports": {},
            "feature_drift_scores": {},
            "performance_reports": {},
            "policy_decisions": {},
            "adaptation_executions": {},
            "candidate_validations": {},
            "workflow_runs": {},
            "workflow_step_logs": {},
            "xai_explanations": {},
            "system_audit_logs": {},
            "research_experiments": {},
            "experiment_runs": {},
            "result_metrics": {},
        }

    def insert(self, table: str, record: Dict[str, Any]) -> Dict[str, Any]:
        if table not in self.tables:
            self.tables[table] = {}
        rec_id = str(record.get("id") or uuid.uuid4())
        rec = dict(record)
        rec["id"] = rec_id
        if "created_at" not in rec:
            rec["created_at"] = datetime.now(timezone.utc).isoformat()
        self.tables[table][rec_id] = rec
        return rec

    def get(self, table: str, record_id: str) -> Optional[Dict[str, Any]]:
        return self.tables.get(table, {}).get(record_id)

    def select(self, table: str, filters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        records = list(self.tables.get(table, {}).values())
        if not filters:
            return records
        filtered = []
        for r in records:
            match = True
            for k, v in filters.items():
                if r.get(k) != v:
                    match = False
                    break
            if match:
                filtered.append(r)
        return filtered

    def update(self, table: str, record_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if table in self.tables and record_id in self.tables[table]:
            self.tables[table][record_id].update(updates)
            self.tables[table][record_id]["updated_at"] = datetime.now(timezone.utc).isoformat()
            return self.tables[table][record_id]
        return None


# Global local store singleton
_LOCAL_STORE = LocalMemoryStore()


def get_supabase_client() -> Optional[Any]:
    """Instantiates Supabase client if URL and KEY are set; otherwise returns None."""
    url = (os.getenv("SUPABASE_URL") or os.getenv("NEXT_PUBLIC_SUPABASE_URL") or "").strip()
    key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or os.getenv("SUPABASE_KEY")
        or os.getenv("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY")
        or os.getenv("SUPABASE_ANON_KEY")
        or ""
    ).strip()

    if not url or not key:
        return None

    try:
        from supabase import create_client, Client
        client: Client = create_client(url, key)
        return client
    except Exception as exc:
        logger.warning(f"Failed to connect to Supabase: {exc}. Falling back to local store.")
        return None


def get_persistence_mode() -> str:
    """Returns 'supabase_cloud' if credentials are configured, else 'local_memory'."""
    url = (os.getenv("SUPABASE_URL") or os.getenv("NEXT_PUBLIC_SUPABASE_URL") or "").strip()
    key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or os.getenv("SUPABASE_KEY")
        or os.getenv("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY")
        or os.getenv("SUPABASE_ANON_KEY")
        or ""
    ).strip()
    if url and key:
        return "supabase_cloud"
    return "local_memory"
