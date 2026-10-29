"""Supabase Client and Dual-Mode (Cloud / Local) Persistence Store."""

from __future__ import annotations
import os
import json
import logging
import threading
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, timezone
import uuid
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("amda.persistence")


class LocalMemoryStore:
    """In-memory thread-safe storage mirroring Supabase tables for local execution and testing."""

    def __init__(self):
        self._lock = threading.RLock()
        self.tables: Dict[str, Dict[str, Dict[str, Any]]] = {
            "projects": {},
            "project_members": {},
            "profiles": {},
            "local_users": {},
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
            "champion_promotions": {},
            "policy_approvals": {},
            "adaptation_audit_events": {},
            "workflow_runs": {},
            "workflow_step_logs": {},
            "xai_explanations": {},
            "system_audit_logs": {},
            "reference_states": {},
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

    def conditional_update(
        self,
        table: str,
        record_id: str,
        expected_status: str,
        updates: Dict[str, Any],
        status_column: str = "status",
    ) -> Optional[Dict[str, Any]]:
        """Updates record only if status_column equals expected_status (optimistic locking)."""
        if table in self.tables and record_id in self.tables[table]:
            rec = self.tables[table][record_id]
            if rec.get(status_column) != expected_status:
                return None
            rec.update(updates)
            rec["updated_at"] = datetime.now(timezone.utc).isoformat()
            return rec
        return None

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
        """Atomically swaps champion status and records promotion audit in one local transaction.

        Guarantees:
        1. Thread-safe serialization on the project store.
        2. Rejection of self-swap (target == incumbent).
        3. Optimistic concurrency check (expected_prior_champion_id must be active champion).
        4. Target candidate eligibility (not champion, not rejected, belongs to project).
        5. Exact-one champion per project invariant.
        6. Atomic creation of champion_promotions audit record.
        7. Idempotent replay if idempotency_key matches an earlier successful swap.
        """
        with self._lock:
            # 1. Reject self-swap
            if str(expected_prior_champion_id) == str(target_candidate_id):
                return None

            # 2. Idempotency replay check
            if idempotency_key and str(idempotency_key).strip():
                clean_key = str(idempotency_key).strip()
                promos = self.tables.get("champion_promotions", {})
                for promo in promos.values():
                    if str(promo.get("project_id")) == str(project_id) and promo.get("idempotency_key") == clean_key:
                        if (
                            str(promo.get("candidate_model_version_id")) == str(target_candidate_id)
                            and promo.get("action_type") == action_type
                            and promo.get("status") == "APPLIED"
                        ):
                            # Replay: retrieve corresponding model version records
                            mvs = self.tables.get("model_versions", {})
                            prior_rec = mvs.get(expected_prior_champion_id, {})
                            target_rec = mvs.get(target_candidate_id, {})
                            return prior_rec, target_rec, promo
                        else:
                            return None  # Idempotency conflict

            mvs = self.tables.get("model_versions", {})
            prior_rec = mvs.get(expected_prior_champion_id)
            target_rec = mvs.get(target_candidate_id)

            if not prior_rec or not target_rec:
                return None

            # Verify prior_rec is currently the active champion
            if not prior_rec.get("is_champion") or prior_rec.get("status") != "active":
                return None

            # Verify target is not already champion and not rejected
            if target_rec.get("is_champion") or target_rec.get("status") == "rejected":
                return None

            # Verify project scope
            p_prior = prior_rec.get("project_id")
            p_target = target_rec.get("project_id")
            if p_prior and str(p_prior) != str(project_id):
                return None
            if p_target and str(p_target) != str(project_id):
                return None

            # Verify no other champion exists for this project (partial unique constraint check)
            for vid, v in mvs.items():
                if vid != expected_prior_champion_id and v.get("is_champion"):
                    v_proj = v.get("project_id")
                    if v_proj and str(v_proj) == str(project_id):
                        return None

            # Execute atomic swap
            now_iso = datetime.now(timezone.utc).isoformat()
            prior_rec["is_champion"] = False
            prior_rec["status"] = "archived"
            prior_rec["updated_at"] = now_iso

            target_rec["is_champion"] = True
            target_rec["status"] = "active"
            target_rec["updated_at"] = now_iso

            # Atomic creation of champion_promotions audit record
            promo_id = str(uuid.uuid4())
            promo_rec = {
                "id": promo_id,
                "project_id": str(project_id),
                "candidate_model_version_id": str(target_candidate_id),
                "prior_champion_version_id": str(expected_prior_champion_id),
                "action_type": action_type,
                "reason": reason.strip(),
                "promoted_by": str(promoted_by) if promoted_by else None,
                "evidence_fingerprint": str(evidence_fingerprint) if evidence_fingerprint else None,
                "status": "APPLIED",
                "metadata": metadata or {},
                "idempotency_key": str(idempotency_key).strip() if idempotency_key else None,
                "created_at": now_iso,
            }
            if "champion_promotions" not in self.tables:
                self.tables["champion_promotions"] = {}
            self.tables["champion_promotions"][promo_id] = promo_rec

            return prior_rec, target_rec, promo_rec

    def delete(self, table: str, record_id: str) -> bool:
        if table in self.tables and record_id in self.tables[table]:
            del self.tables[table][record_id]
            return True
        return False


# Global local store singleton
_LOCAL_STORE = LocalMemoryStore()


def get_supabase_client() -> Optional[Any]:
    """Instantiates Supabase client if URL and KEY are set and not in local_memory mode; otherwise returns None."""
    if get_persistence_mode() == "local_memory":
        return None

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
    """Returns 'supabase_cloud' if credentials are configured and not overridden by local mode, else 'local_memory'."""
    explicit_mode = (os.getenv("AMDA_PERSISTENCE_MODE") or os.getenv("PERSISTENCE_MODE") or "").strip().lower()
    if explicit_mode in ("local_memory", "local", "memory", "test"):
        return "local_memory"
    if explicit_mode in ("supabase_cloud", "supabase", "postgres"):
        return "supabase_cloud"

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
