"""AMDA Stage 4.3 Safe Champion Promotion and Rollback Lifecycle Service.

Orchestrates human-in-the-loop authorization, pre-flight artifact smoke validation,
atomic compare-and-swap (CAS) database replacement, and immutable audit logging.

Strict Guarantees:
1. Zero Automatic Promotion: Promotion requires explicit admin/owner request.
2. Invariant Preservation: Enforces exactly one champion per operational project.
3. Concurrency Protection: Rejects stale champion versions and competing CAS transitions.
4. Pre-Flight Verification: Corrupted or missing artifacts reject before persistence mutation.
5. Safe Rollback: Prohibits self-rollback and rejects rejected/corrupted historical models.
"""

from __future__ import annotations
import os
import uuid
import logging
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple

import joblib
import numpy as np
from fastapi import HTTPException, status

from ..api.security import AuthUser, verify_project_ownership
from ..persistence.repository import (
    AMDARepository,
    repo as global_repo,
    ChampionSwapError,
    ChampionSwapClientError,
    ChampionSwapDatabaseError,
    ChampionSwapConnectionError,
    ChampionSwapUncertainCommitError,
)
from ..models.registry import ModelRegistry
from ..models.artifacts import safe_load_artifact
from ..storage import ensure_local
from .candidate_evaluation_policy import MultiMetricPolicyConfig

logger = logging.getLogger("amda.services.champion_lifecycle")


# ==============================================================================
# Evaluation Policy Specification Catalog (Stage 4.3.2)
# ==============================================================================

PROVISIONAL_POLICY_VERSION = "provisional_macro_f1_v1"

# Registered evaluation policies recognized by the platform
KNOWN_EVALUATION_POLICIES = {
    PROVISIONAL_POLICY_VERSION,
    "multi_metric_v1",
}

# Policies that are strictly provisional/diagnostic and CANNOT authorize promotion
PROVISIONAL_EVALUATION_POLICIES = {
    PROVISIONAL_POLICY_VERSION,
}


class ChampionLifecycleService:
    """Manages explicit champion promotion, rollback, and historical lineage tracking."""

    def __init__(
        self,
        repo: Optional[AMDARepository] = None,
        registry: Optional[ModelRegistry] = None,
    ):
        self.repo = repo or global_repo
        self.registry = registry or ModelRegistry()

    def get_approved_evaluation_policies(self, project_id: str) -> List[str]:
        """Returns the list of explicitly approved evaluation policy versions for a project.

        Authoritative source: public.policy_approvals table.
        Legacy project metadata is non-authoritative and ignored.
        """
        approved_set = set()
        try:
            records = self.repo.list_policy_approvals(str(project_id), status="approved")
            for r in records:
                ver = r.get("policy_version")
                if ver:
                    approved_set.add(str(ver))
        except Exception as exc:
            logger.warning(f"Failed to query policy approvals for project {project_id}: {exc}")

        return sorted(list(approved_set))

    def approve_evaluation_policy_for_project(
        self,
        project_id: str,
        policy_version: str,
        user: AuthUser,
        policy_content_hash: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Explicitly authorizes an evaluation policy version and exact content fingerprint for a project.

        Requires admin or owner role.
        Enforces server-side verification: rejects unknown, provisional, and non-canonical policies.
        Persists structured approval record into policy_approvals table, project metadata, and records audit event.
        """
        verify_project_ownership(project_id, user, required_role="admin")

        if not policy_version or not str(policy_version).strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Policy version cannot be empty.",
            )

        policy_ver = str(policy_version).strip()
        if policy_ver not in KNOWN_EVALUATION_POLICIES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"UNKNOWN_POLICY_VERSION: '{policy_ver}' is not a registered policy version.",
            )
        if policy_ver in PROVISIONAL_EVALUATION_POLICIES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"PROVISIONAL_POLICY_CANNOT_BE_APPROVED: '{policy_ver}' is provisional and cannot be approved for promotion.",
            )

        project = self.repo.get_by_id("projects", str(project_id))
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Project '{project_id}' not found.",
            )

        # Canonical configuration fingerprint resolution
        if policy_ver == "multi_metric_v1":
            canonical_cfg = MultiMetricPolicyConfig()
            canonical_hash = canonical_cfg.content_hash()
            if policy_content_hash is not None and str(policy_content_hash).strip():
                clean_hash = str(policy_content_hash).strip()
                if clean_hash != canonical_hash:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"NON_CANONICAL_POLICY_CONFIG: Supplied policy content hash '{clean_hash}' "
                            f"does not match canonical approved configuration '{canonical_hash}'."
                        ),
                    )
            else:
                clean_hash = canonical_hash
        else:
            clean_hash = str(policy_content_hash).strip() if policy_content_hash else "canonical"

        # 1. Store structured policy approval record
        self.repo.store_policy_approval(
            project_id=str(project_id),
            policy_version=policy_ver,
            policy_content_hash=clean_hash,
            approved_by=str(user.id),
            status="approved",
            metadata={"approved_by_email": user.email},
        )

        # 2. Update project metadata for backwards compatibility (labelled non-authoritative mirror)
        metadata = dict(project.get("metadata") or {})
        approved = list(metadata.get("approved_evaluation_policy_versions") or [])
        if policy_ver not in approved:
            approved.append(policy_ver)
            metadata["approved_evaluation_policy_versions"] = approved

        fingerprints = dict(metadata.get("approved_policy_fingerprints") or {})
        fp_list = list(fingerprints.get(policy_ver) or [])
        if clean_hash not in fp_list:
            fp_list.append(clean_hash)
            fingerprints[policy_ver] = fp_list
            metadata["approved_policy_fingerprints"] = fingerprints

        metadata["policy_approval_authoritative_source"] = "public.policy_approvals"
        metadata["approved_evaluation_policy_versions_note"] = "Non-authoritative mirror; authoritative source is public.policy_approvals"
        self.repo.update("projects", str(project_id), {"metadata": metadata})

        # 3. Store immutable audit event
        self.repo.store_adaptation_audit_event(
            execution_id=str(uuid.uuid4()),
            project_id=str(project_id),
            event_type="EVALUATION_POLICY_APPROVED",
            performed_by=str(user.id),
            payload={
                "policy_version": policy_ver,
                "policy_content_hash": clean_hash,
                "approved_at": datetime.now(timezone.utc).isoformat(),
            },
        )

        return {
            "status": "SUCCESS",
            "project_id": str(project_id),
            "approved_policy_version": policy_ver,
            "approved_policy_content_hash": clean_hash,
            "approved_policies": approved,
        }

    def revoke_evaluation_policy_for_project(
        self,
        project_id: str,
        policy_version: str,
        user: AuthUser,
        policy_content_hash: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Revokes an approved evaluation policy for a project (Admin/Owner only)."""
        verify_project_ownership(project_id, user, required_role="admin")

        policy_ver = str(policy_version).strip()
        if policy_ver == "multi_metric_v1" and not policy_content_hash:
            policy_content_hash = MultiMetricPolicyConfig().content_hash()

        clean_hash = str(policy_content_hash).strip() if policy_content_hash else ""

        # 1. Update structured approval table
        self.repo.revoke_policy_approval(
            project_id=str(project_id),
            policy_version=policy_ver,
            policy_content_hash=clean_hash,
            revoked_by=str(user.id),
        )

        # 2. Update project metadata (non-authoritative mirror)
        project = self.repo.get_by_id("projects", str(project_id))
        if project:
            metadata = dict(project.get("metadata") or {})
            approved = list(metadata.get("approved_evaluation_policy_versions") or [])
            if policy_ver in approved:
                approved.remove(policy_ver)
                metadata["approved_evaluation_policy_versions"] = approved

            fingerprints = dict(metadata.get("approved_policy_fingerprints") or {})
            if policy_ver in fingerprints:
                fp_list = list(fingerprints[policy_ver])
                if clean_hash in fp_list:
                    fp_list.remove(clean_hash)
                fingerprints[policy_ver] = fp_list
                metadata["approved_policy_fingerprints"] = fingerprints

            metadata["policy_approval_authoritative_source"] = "public.policy_approvals"
            metadata["approved_evaluation_policy_versions_note"] = "Non-authoritative mirror; authoritative source is public.policy_approvals"
            self.repo.update("projects", str(project_id), {"metadata": metadata})

        # 3. Store immutable audit event
        self.repo.store_adaptation_audit_event(
            execution_id=str(uuid.uuid4()),
            project_id=str(project_id),
            event_type="EVALUATION_POLICY_REVOKED",
            performed_by=str(user.id),
            payload={
                "policy_version": policy_ver,
                "policy_content_hash": clean_hash,
                "revoked_at": datetime.now(timezone.utc).isoformat(),
            },
        )

        return {
            "status": "SUCCESS",
            "project_id": str(project_id),
            "revoked_policy_version": policy_ver,
            "revoked_policy_content_hash": clean_hash,
        }

    def promote_candidate(
        self,
        project_id: str,
        candidate_model_version_id: str,
        expected_current_champion_version_id: str,
        expected_evidence_fingerprint: str,
        user: AuthUser,
        promotion_reason: str,
    ) -> Dict[str, Any]:
        """Explicitly promotes an authorized, validated candidate to active champion."""
        # 1. Role and Tenant Verification (admin or owner required)
        verify_project_ownership(project_id, user, required_role="admin")

        if not promotion_reason or not promotion_reason.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Promotion reason cannot be empty.",
            )

        # 2. Candidate Model Verification
        cand_ver = self.repo.get_by_id("model_versions", candidate_model_version_id)
        if not cand_ver:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Candidate model version '{candidate_model_version_id}' not found.",
            )

        cand_model = self.repo.get_by_id("models", str(cand_ver.get("model_id")))
        if not cand_model or str(cand_model.get("project_id")) != str(project_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Candidate model version does not belong to project '{project_id}'.",
            )

        if cand_ver.get("is_champion"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"ALREADY_CHAMPION: Model version '{candidate_model_version_id}' is already the active champion.",
            )

        if cand_ver.get("status") == "rejected":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="REJECTED_CANDIDATE_CANNOT_BE_PROMOTED: Candidate model version was rejected by validation gate.",
            )

        # 3. Verification of Candidate Validation Record, Evidence Binding, and Policy Gate
        validations = self.repo.select(
            "candidate_validations",
            filters={"candidate_model_version_id": str(candidate_model_version_id)},
        )
        if not validations or not any(v.get("passed") for v in validations):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"CANDIDATE_NOT_VALIDATED: Candidate model version '{candidate_model_version_id}' has no passing validation record.",
            )

        val_rec = [v for v in validations if v.get("passed")][-1]

        # 3a. Binding Checks (execution, project, candidate, incumbent, fingerprint)
        execution_id = val_rec.get("execution_id")
        if not execution_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="VALIDATION_UNBOUND_ERROR: Validation record is not bound to an adaptation execution.",
            )

        execution = self.repo.get_adaptation_execution(str(execution_id))
        if not execution:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"VALIDATION_EXECUTION_NOT_FOUND: Bound execution '{execution_id}' not found.",
            )

        if str(execution.get("project_id")) != str(project_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"VALIDATION_PROJECT_MISMATCH: Execution belongs to project '{execution.get('project_id')}', not '{project_id}'.",
            )

        # Baseline incumbent binding: ensure candidate was validated against expected current champion
        baseline_id = val_rec.get("baseline_model_version_id")
        if not baseline_id or str(baseline_id) != str(expected_current_champion_version_id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"STALE_CHAMPION_ERROR: Candidate was evaluated against baseline champion '{baseline_id}', "
                    f"which does not match expected current champion '{expected_current_champion_version_id}'."
                ),
            )

        # Evidence fingerprint binding: ensure validation matches authoritative execution evidence
        exec_fp = execution.get("evidence_fingerprint")
        if not exec_fp or exec_fp != expected_evidence_fingerprint:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"STALE_EVIDENCE_ERROR: Provided evidence fingerprint '{expected_evidence_fingerprint}' "
                    f"does not match execution evidence fingerprint '{exec_fp}'."
                ),
            )

        # 3b. Policy Provenance & Exact Fingerprint Gate (DEF-AUDIT-03 Fail-Closed Enforcement)
        baseline_metrics = val_rec.get("baseline_metrics") or {}
        candidate_metrics = val_rec.get("candidate_metrics") or {}
        raw_policy_ver = (
            val_rec.get("policy_version")
            or val_rec.get("evaluation_policy_version")
            or baseline_metrics.get("evaluation_policy_version")
            or candidate_metrics.get("evaluation_policy_version")
        )

        # Legacy validation check: reject records without policy-version provenance
        if not raw_policy_ver or not str(raw_policy_ver).strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "POLICY_APPROVAL_PENDING: Legacy validation record lacks evaluation policy version provenance. "
                    "Promotion requires candidate evaluation under an explicitly approved evaluation policy."
                ),
            )

        policy_ver_str = str(raw_policy_ver).strip()

        # Unknown policy check: reject uncataloged policy versions
        if policy_ver_str not in KNOWN_EVALUATION_POLICIES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"POLICY_APPROVAL_PENDING: Unknown evaluation policy version '{policy_ver_str}'. "
                    f"Registered policy versions: {sorted(list(KNOWN_EVALUATION_POLICIES))}."
                ),
            )

        # Provisional policy check: heuristic cannot independently authorize promotion
        if policy_ver_str in PROVISIONAL_EVALUATION_POLICIES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"POLICY_APPROVAL_PENDING: Policy version '{policy_ver_str}' is provisional (+0.0100 Macro-F1 heuristic) "
                    "and does not independently authorize champion promotion. Promotion requires an approved production policy."
                ),
            )

        # Exact policy configuration fingerprint verification (DEF-AUDIT-03)
        raw_content_hash = (
            val_rec.get("policy_content_hash")
            or baseline_metrics.get("policy_content_hash")
            or candidate_metrics.get("policy_content_hash")
        )
        if not raw_content_hash or not str(raw_content_hash).strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "POLICY_APPROVAL_PENDING: Candidate validation record lacks required policy configuration "
                    "content fingerprint (policy_content_hash). Promotion fails closed."
                ),
            )

        content_hash_str = str(raw_content_hash).strip()
        # Verify format (16-char hex)
        if len(content_hash_str) != 16 or not all(c in "0123456789abcdefABCDEF" for c in content_hash_str):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"POLICY_APPROVAL_PENDING: Malformed policy configuration content fingerprint '{content_hash_str}'. "
                    "Must be a 16-character hexadecimal string."
                ),
            )

        # Verify against canonical registered configuration
        if policy_ver_str == "multi_metric_v1":
            canonical_hash = MultiMetricPolicyConfig().content_hash()
            if content_hash_str != canonical_hash:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"POLICY_APPROVAL_PENDING: Policy configuration fingerprint '{content_hash_str}' does not "
                        f"match canonical registered configuration '{canonical_hash}'. Changed thresholds require a new registered policy version."
                    ),
                )

        # Single-source project approval check: exact (project_id, policy_version, policy_content_hash)
        # must be active in the authoritative public.policy_approvals table.
        # Legacy projects.metadata is non-authoritative and CANNOT independently authorize promotion.
        approval = self.repo.get_policy_approval(project_id, policy_ver_str, content_hash_str)

        if approval and approval.get("status") == "revoked":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"POLICY_APPROVAL_PENDING: Evaluation policy approval for '{policy_ver_str}' with fingerprint '{content_hash_str}' "
                    f"has been revoked for project '{project_id}'."
                ),
            )

        if not approval or approval.get("status") != "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"POLICY_APPROVAL_PENDING: Evaluation policy version '{policy_ver_str}' with fingerprint '{content_hash_str}' "
                    f"has not been approved for project '{project_id}'. Explicit server-side policy approval in authoritative policy_approvals "
                    "is required prior to promotion. Legacy project metadata cannot authorize promotion."
                ),
            )

        # Enforce exact match on all binding attributes
        if (
            str(approval.get("project_id")) != str(project_id)
            or str(approval.get("policy_version")).strip() != policy_ver_str
            or str(approval.get("policy_content_hash")).strip() != content_hash_str
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="POLICY_APPROVAL_PENDING: Policy approval record parameters do not match exact validation provenance.",
            )

        # 4. Verify Expected Current Champion
        champ_tuple = self.repo.get_champion_model_version(project_id)
        if not champ_tuple:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="NO_ACTIVE_CHAMPION: Project has no active champion model.",
            )
        _, incumb_ver = champ_tuple
        if str(incumb_ver.get("id")) != str(expected_current_champion_version_id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"STALE_CHAMPION_ERROR: Expected champion version '{expected_current_champion_version_id}' "
                    f"does not match current active champion '{incumb_ver.get('id')}'."
                ),
            )

        # 5. Pre-Flight Artifact Smoke Validation
        cand_storage_path = cand_ver.get("storage_path")
        if not cand_storage_path or not ensure_local(cand_storage_path).exists():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"CANDIDATE_ARTIFACT_UNREADABLE: Candidate model artifact file not found on disk at '{cand_storage_path}'.",
            )

        cand_prep_path = ensure_local(Path(cand_storage_path).parent / "preprocessor.joblib")
        if not cand_prep_path.exists():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"CANDIDATE_ARTIFACT_UNREADABLE: Candidate preprocessor artifact file not found on disk at '{cand_prep_path}'.",
            )

        try:
            cand_model_obj = safe_load_artifact(cand_storage_path)
            cand_prep_obj = safe_load_artifact(cand_prep_path)
        except Exception as load_err:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"CANDIDATE_ARTIFACT_UNREADABLE: Candidate artifact could not be loaded: {load_err}",
            )

        if not hasattr(cand_prep_obj, "transform") or not hasattr(cand_model_obj, "predict"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="CANDIDATE_ARTIFACT_UNREADABLE: Candidate artifacts lack required 'transform' or 'predict' methods.",
            )

        # 6. Atomic Compare-And-Swap (CAS) Champion Replacement & Lineage in 1 Transaction (Stage 4.3.4)
        idempotency_key = f"promo_{project_id}_{candidate_model_version_id}_{expected_evidence_fingerprint}"
        try:
            swap_res = self.repo.atomic_swap_champion(
                project_id=str(project_id),
                expected_prior_champion_id=str(expected_current_champion_version_id),
                target_candidate_id=str(candidate_model_version_id),
                action_type="PROMOTION",
                reason=promotion_reason.strip(),
                promoted_by=str(user.id),
                evidence_fingerprint=expected_evidence_fingerprint,
                metadata={
                    "validation_gain": val_rec.get("gain"),
                    "candidate_metrics": val_rec.get("candidate_metrics"),
                },
                idempotency_key=idempotency_key,
            )
        except ChampionSwapDatabaseError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"CHAMPION_SWAP_DATABASE_ERROR: {exc}",
            ) from exc
        except ChampionSwapUncertainCommitError as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=f"CHAMPION_SWAP_UNCERTAIN_COMMIT: {exc}",
            ) from exc
        except ChampionSwapConnectionError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"CHAMPION_SWAP_CONNECTION_ERROR: {exc}",
            ) from exc
        except ChampionSwapClientError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"CHAMPION_SWAP_CLIENT_ERROR: {exc}",
            ) from exc

        if not swap_res:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="STALE_CHAMPION_ERROR: Atomic champion swap failed due to concurrent modification or precondition failure.",
            )

        prior_rec, new_champ_rec, promotion_rec = swap_res
        now_iso = promotion_rec.get("created_at") or datetime.now(timezone.utc).isoformat()

        # 7. Record Audit Event
        self.repo.store_adaptation_audit_event(
            execution_id=str(execution_id) if execution_id else str(uuid.uuid4()),
            project_id=str(project_id),
            event_type="CHAMPION_PROMOTED",
            performed_by=str(user.id),
            payload={
                "candidate_model_version_id": str(candidate_model_version_id),
                "prior_champion_version_id": str(expected_current_champion_version_id),
                "evidence_fingerprint": expected_evidence_fingerprint,
                "reason": promotion_reason.strip(),
                "promotion_id": str(promotion_rec.get("id")),
            },
        )

        # 8. Post-Commit Cache Sync (Non-fatal / derived representation)
        try:
            reg_entry = self.registry.find_by_artifact_path(cand_storage_path)
            if reg_entry is None:
                raise KeyError(f"No registry entry owns artifact '{cand_storage_path}'.")
            self.registry.promote_to_active(reg_entry.model_id)
        except Exception as reg_exc:
            logger.warning("Derived manifest cache sync notice: %s", reg_exc)

        return {
            "status": "SUCCESS",
            "action_type": "PROMOTION",
            "project_id": str(project_id),
            "promotion_id": str(promotion_rec.get("id")),
            "new_champion_version_id": str(candidate_model_version_id),
            "prior_champion_version_id": str(expected_current_champion_version_id),
            "evidence_fingerprint": expected_evidence_fingerprint,
            "promoted_at": now_iso,
            "promoted_by": str(user.id),
            "reason": promotion_reason.strip(),
        }

    def rollback_champion(
        self,
        project_id: str,
        target_model_version_id: str,
        expected_current_champion_version_id: str,
        user: AuthUser,
        rollback_reason: str,
    ) -> Dict[str, Any]:
        """Rolls back project champion to a previously verified, known-good model version."""
        # 1. Role and Tenant Verification
        verify_project_ownership(project_id, user, required_role="admin")

        if not rollback_reason or not rollback_reason.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Rollback reason cannot be empty.",
            )

        # 2. Self-Rollback Rejection Rule
        if str(target_model_version_id) == str(expected_current_champion_version_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"CANNOT_ROLLBACK_TO_CURRENT_CHAMPION: Target model version '{target_model_version_id}' is already the active champion.",
            )

        # 3. Target Model Version Verification
        target_ver = self.repo.get_by_id("model_versions", target_model_version_id)
        if not target_ver:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Target model version '{target_model_version_id}' not found.",
            )

        target_model = self.repo.get_by_id("models", str(target_ver.get("model_id")))
        if not target_model or str(target_model.get("project_id")) != str(project_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Target model version does not belong to project '{project_id}'.",
            )

        if target_ver.get("status") == "rejected":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="CANNOT_ROLLBACK_TO_REJECTED_MODEL: Target model version was previously rejected by validation gate.",
            )

        # 4. Verify Expected Current Champion
        champ_tuple = self.repo.get_champion_model_version(project_id)
        if not champ_tuple:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="NO_ACTIVE_CHAMPION: Project has no active champion model.",
            )
        _, incumb_ver = champ_tuple
        if str(incumb_ver.get("id")) != str(expected_current_champion_version_id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"STALE_CHAMPION_ERROR: Expected current champion '{expected_current_champion_version_id}' "
                    f"does not match active champion '{incumb_ver.get('id')}'."
                ),
            )

        # 5. Pre-Flight Artifact Smoke Validation
        target_storage_path = target_ver.get("storage_path")
        if not target_storage_path or not ensure_local(target_storage_path).exists():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"TARGET_ARTIFACT_CORRUPTED: Target model artifact file not found on disk at '{target_storage_path}'.",
            )

        target_prep_path = ensure_local(Path(target_storage_path).parent / "preprocessor.joblib")
        if not target_prep_path.exists():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"TARGET_ARTIFACT_CORRUPTED: Target preprocessor artifact file not found on disk at '{target_prep_path}'.",
            )

        try:
            target_model_obj = safe_load_artifact(target_storage_path)
            target_prep_obj = safe_load_artifact(target_prep_path)
        except Exception as load_err:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"TARGET_ARTIFACT_CORRUPTED: Target artifact could not be loaded: {load_err}",
            )

        if not hasattr(target_prep_obj, "transform") or not hasattr(target_model_obj, "predict"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="TARGET_ARTIFACT_CORRUPTED: Target artifacts lack required 'transform' or 'predict' methods.",
            )

        # 6. Atomic CAS Swap & Lineage in 1 Transaction (Stage 4.3.4)
        idempotency_key = f"rollback_{project_id}_{target_model_version_id}_{int(datetime.now(timezone.utc).timestamp())}"
        swap_res = self.repo.atomic_swap_champion(
            project_id=str(project_id),
            expected_prior_champion_id=str(expected_current_champion_version_id),
            target_candidate_id=str(target_model_version_id),
            action_type="ROLLBACK",
            reason=rollback_reason.strip(),
            promoted_by=str(user.id),
            metadata={"restored_version_number": target_ver.get("version_number")},
            idempotency_key=idempotency_key,
        )
        if not swap_res:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="STALE_CHAMPION_ERROR: Atomic champion swap failed due to concurrent modification or precondition failure.",
            )

        prior_rec, new_champ_rec, rollback_rec = swap_res
        now_iso = rollback_rec.get("created_at") or datetime.now(timezone.utc).isoformat()

        # 7. Record Immutable Lineage and Audit Event
        self.repo.store_adaptation_audit_event(
            execution_id=str(uuid.uuid4()),
            project_id=str(project_id),
            event_type="CHAMPION_ROLLBACK",
            performed_by=str(user.id),
            payload={
                "restored_model_version_id": str(target_model_version_id),
                "prior_champion_version_id": str(expected_current_champion_version_id),
                "reason": rollback_reason.strip(),
                "rollback_id": str(rollback_rec.get("id")),
            },
        )

        # 8. Post-Commit Cache Sync
        try:
            reg_entry = self.registry.find_by_artifact_path(target_storage_path)
            if reg_entry is None:
                raise KeyError(f"No registry entry owns artifact '{target_storage_path}'.")
            self.registry.promote_to_active(reg_entry.model_id)
        except Exception as reg_exc:
            logger.warning("Derived manifest cache sync notice: %s", reg_exc)

        return {
            "status": "SUCCESS",
            "action_type": "ROLLBACK",
            "project_id": str(project_id),
            "rollback_id": str(rollback_rec.get("id")),
            "new_champion_version_id": str(target_model_version_id),
            "prior_champion_version_id": str(expected_current_champion_version_id),
            "restored_at": now_iso,
            "performed_by": str(user.id),
            "reason": rollback_reason.strip(),
        }

    def get_champion_history(
        self,
        project_id: str,
        user: AuthUser,
    ) -> List[Dict[str, Any]]:
        """Retrieves timeline of champion promotions and rollbacks for authorized project."""
        verify_project_ownership(project_id, user, required_role="viewer")
        return self.repo.list_champion_promotions(project_id)


# Global service singleton
champion_lifecycle_service = ChampionLifecycleService()
