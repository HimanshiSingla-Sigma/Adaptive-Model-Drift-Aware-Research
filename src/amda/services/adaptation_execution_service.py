"""AMDA Stage 4.2 Safe Adaptation Execution Engine Service.

Orchestrates human-in-the-loop approval, safe candidate model execution,
leakage-free preprocessing, deterministic candidate validation, and champion protection.

Strict Boundary Guarantees:
1. Zero Automatic Promotion: Candidate models remain status='candidate' (or 'rejected').
   Incumbent champion models are never modified or demoted in Stage 4.2.
2. Tenant Isolation: All actions require server-side project verification with RBAC.
3. Action Integrity: Full retraining for RETRAIN; incremental partial_fit check for UPDATE;
   gated validation of a historical champion for REUSE (protocol v1.1); structured rejection for SKIP.
4. Idempotency & Concurrency: Unique idempotency key protects against duplicate execution jobs.
"""

from __future__ import annotations
import os
import time
import uuid
import logging
from enum import Enum
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple, Set

import numpy as np
import pandas as pd
from fastapi import HTTPException, status
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score, confusion_matrix

from ..api.security import AuthUser, verify_project_ownership, resolve_secure_dataset_path
from ..persistence.repository import AMDARepository
from ..models.registry import ModelRegistry, RegisteredModel
from ..models.artifacts import safe_load_artifact, file_sha256
from ..storage import ensure_local, persist
from .monitoring_service import monitoring_service, _encode_labels
from .candidate_evaluation_policy import (
    MultiMetricEvaluationPolicy,
    MultiMetricPolicyConfig,
    EvaluationOutcome,
    default_evaluation_policy,
)
from ..agents.automl_tools import (
    clean_dataset_tool,
    preprocess_features_tool,
    transform_and_split_tool,
    train_supervised_model_tool,
    TabularPreprocessor,
)

logger = logging.getLogger("amda.services.adaptation_execution")


class ExecutionStatus(str, Enum):
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


VALID_TRANSITIONS: Dict[ExecutionStatus, Set[ExecutionStatus]] = {
    ExecutionStatus.PENDING_APPROVAL: {
        ExecutionStatus.APPROVED,
        ExecutionStatus.REJECTED,
        ExecutionStatus.CANCELLED,
    },
    ExecutionStatus.APPROVED: {
        ExecutionStatus.QUEUED,
        ExecutionStatus.RUNNING,
        ExecutionStatus.CANCELLED,
    },
    ExecutionStatus.QUEUED: {
        ExecutionStatus.RUNNING,
        ExecutionStatus.CANCELLED,
        ExecutionStatus.FAILED,
    },
    ExecutionStatus.RUNNING: {
        ExecutionStatus.SUCCEEDED,
        ExecutionStatus.FAILED,
        ExecutionStatus.CANCELLED,
    },
    ExecutionStatus.SUCCEEDED: set(),  # Terminal
    ExecutionStatus.FAILED: set(),     # Terminal
    ExecutionStatus.CANCELLED: set(),  # Terminal
    ExecutionStatus.REJECTED: set(),   # Terminal
}


class AdaptationExecutionService:
    """Manages the lifecycle of approved adaptation recommendations and safe candidate execution."""

    def __init__(self, repo: Optional[AMDARepository] = None, registry: Optional[ModelRegistry] = None):
        self.repo = repo or AMDARepository()
        self.registry = registry or ModelRegistry()

    def _validate_transition(self, current_status: str, new_status: str) -> None:
        """Enforces the finite state machine transition contract."""
        try:
            curr = ExecutionStatus(current_status)
            target = ExecutionStatus(new_status)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid execution status value: {exc}",
            )

        if target not in VALID_TRANSITIONS.get(curr, set()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Illegal execution lifecycle transition: '{curr.value}' -> '{target.value}'. Allowed: {[s.value for s in VALID_TRANSITIONS.get(curr, set())]}",
            )

    @staticmethod
    def _attempt_key(decision_id: str, fingerprint: str, attempt: int) -> str:
        """Idempotency key of one execution attempt. Attempt 1 keeps the original key format."""
        base = f"exec_{decision_id}_{fingerprint}"
        return base if attempt == 1 else f"{base}_attempt{attempt}"

    def _latest_attempt(self, decision_id: str, fingerprint: str) -> tuple:
        """(latest execution record or None, its attempt number; 0 when none exists).

        U11: a FAILED or CANCELLED attempt may be followed by a new attempt for the same decision and evidence;
        earlier attempts are never modified. REJECTED is terminal for the decision.
        """
        latest, attempt = None, 0
        while True:
            record = self.repo.get_adaptation_execution_by_idempotency_key(
                self._attempt_key(decision_id, fingerprint, attempt + 1)
            )
            if not record:
                return latest, attempt
            latest, attempt = record, attempt + 1

    # --------------------------------------------------------------------------
    # 1. Execution Plan Inspection
    # --------------------------------------------------------------------------

    def get_execution_plan(self, decision_id: str, user: AuthUser) -> Dict[str, Any]:
        """Provides an authoritative, pre-execution dry-run plan for an adaptation decision."""
        decision = self.repo.get_by_id("policy_decisions", decision_id)
        if not decision:
            raise HTTPException(status_code=404, detail=f"Decision '{decision_id}' not found.")

        project_id = str(decision.get("project_id"))
        verify_project_ownership(project_id, user, required_role="viewer")

        selected_action = decision.get("selected_action", "SKIP")
        evidence_fingerprint = decision.get("evidence_fingerprint", "")
        source_model_version_id = decision.get("model_version_id")

        # Check current champion
        current_champ = self.repo.get_champion_model_version(project_id)
        is_stale = False
        stale_reason = None

        if current_champ:
            _, champ_ver = current_champ
            if source_model_version_id and str(champ_ver.get("id")) != str(source_model_version_id):
                is_stale = True
                stale_reason = (
                    f"Decision was made on model version '{source_model_version_id}', "
                    f"but project champion has changed to '{champ_ver.get('id')}'."
                )
        else:
            is_stale = True
            stale_reason = "No active champion model exists for this project."

        # Inspect model type for incremental capability
        model_type = "unknown"
        supports_incremental = False
        if current_champ:
            _, champ_ver = current_champ
            model_type = champ_ver.get("algorithm", "random_forest")
            # In scikit-learn, SGD, PassiveAggressive, etc. support partial_fit
            supports_incremental = model_type.lower() in ("sgd", "passive_aggressive", "perceptron", "multinomial_nb")

        # Resolve feasibility
        can_execute = True
        feasibility_notes = []

        if is_stale:
            can_execute = False
            feasibility_notes.append(stale_reason)

        if selected_action == "SKIP":
            can_execute = False
            feasibility_notes.append("Action is SKIP: Recommendation indicates adaptation is not justified or evidence is insufficient.")
        elif selected_action == "UPDATE" and not supports_incremental:
            can_execute = False
            feasibility_notes.append(
                f"Action is UPDATE, but incumbent model type '{model_type}' does not support incremental update (partial_fit). "
                f"Full retraining fallback requires a separate policy approval."
            )

        # Check existing execution job
        current_job, current_attempt = self._latest_attempt(decision_id, decision.get("evidence_fingerprint", ""))

        return {
            "decision_id": decision_id,
            "project_id": project_id,
            "selected_action": selected_action,
            "evidence_fingerprint": evidence_fingerprint,
            "source_model_version_id": source_model_version_id,
            "current_champion_version_id": str(champ_ver.get("id")) if current_champ else None,
            "model_type": model_type,
            "supports_incremental": supports_incremental,
            "is_stale": is_stale,
            "stale_reason": stale_reason,
            "can_execute": can_execute,
            "feasibility_notes": feasibility_notes,
            "acceptance_policy": {
                "metric": "macro_f1",
                "margin_threshold": 0.0100,
                "description": "Candidate must outperform incumbent champion by at least +0.0100 Macro-F1 on holdout validation data.",
            },
            "job_status": current_job.get("status") if current_job else ExecutionStatus.PENDING_APPROVAL.value,
            "existing_execution_id": current_job.get("id") if current_job else None,
            "execution_attempt": current_attempt,
        }

    # --------------------------------------------------------------------------
    # 2. Approval and Rejection Handling
    # --------------------------------------------------------------------------

    def approve_recommendation(
        self,
        decision_id: str,
        user: AuthUser,
        expected_fingerprint: str,
        review_notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Explicitly authorizes an adaptation recommendation for execution."""
        if not expected_fingerprint or not str(expected_fingerprint).strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="MISSING_FINGERPRINT_ERROR: 'expected_fingerprint' is required to authorize execution and prevent stale approvals.",
            )
        expected_fp = str(expected_fingerprint).strip()

        decision = self.repo.get_by_id("policy_decisions", decision_id)
        if not decision:
            raise HTTPException(status_code=404, detail=f"Decision '{decision_id}' not found.")

        project_id = str(decision.get("project_id"))
        verify_project_ownership(project_id, user, required_role="editor")

        selected_action = decision.get("selected_action", "SKIP")
        if selected_action == "SKIP":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="EXECUTION_INELIGIBLE_FOR_SKIP: Cannot approve or execute a SKIP decision.",
            )

        actual_fingerprint = decision.get("evidence_fingerprint", "")
        if expected_fp != actual_fingerprint:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"STALE_EVIDENCE_ERROR: Expected fingerprint '{expected_fp}' does not match current evidence '{actual_fingerprint}'.",
            )

        # Check champion staleness
        source_model_version_id = decision.get("model_version_id")
        current_champ = self.repo.get_champion_model_version(project_id)
        if not current_champ:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="CHAMPION_MISMATCH_ERROR: No active champion model found for project.",
            )
        _, champ_ver = current_champ
        if source_model_version_id and str(champ_ver.get("id")) != str(source_model_version_id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"CHAMPION_MISMATCH_ERROR: Decision was evaluated for champion version '{source_model_version_id}', "
                    f"but active champion has changed to '{champ_ver.get('id')}'."
                ),
            )

        existing, attempt = self._latest_attempt(decision_id, actual_fingerprint)
        now_iso = datetime.now(timezone.utc).isoformat()

        if existing:
            current_status = existing.get("status")
            if current_status in (
                ExecutionStatus.APPROVED.value, ExecutionStatus.QUEUED.value,
                ExecutionStatus.RUNNING.value, ExecutionStatus.SUCCEEDED.value,
            ):
                return existing
            if current_status == ExecutionStatus.REJECTED.value:
                # U11: a rejection is final for this decision; it is never overwritten.
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"DECISION_REJECTED: Decision '{decision_id}' was rejected "
                        f"({existing.get('rejection_reason')!r}). Rejection is final; run monitoring again to obtain a fresh decision."
                    ),
                )
            if current_status == ExecutionStatus.PENDING_APPROVAL.value:
                self._validate_transition(current_status, ExecutionStatus.APPROVED.value)
                updated = self.repo.atomic_transition_adaptation_execution_status(
                    execution_id=existing["id"],
                    expected_prior_status=current_status,
                    new_status=ExecutionStatus.APPROVED.value,
                    additional_updates={"approved_by": str(user.id), "approved_at": now_iso},
                )
                if not updated:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"CONCURRENT_MODIFICATION_ERROR: Execution '{existing['id']}' status conflict during approval.",
                    )
                self.repo.store_adaptation_audit_event(
                    execution_id=existing["id"],
                    project_id=project_id,
                    event_type="APPROVED",
                    performed_by=str(user.id),
                    payload={"review_notes": review_notes, "action_type": selected_action, "attempt": attempt},
                )
                return updated
            # FAILED or CANCELLED: fall through and open the next attempt; the earlier one stays unchanged.

        previous_execution_id = existing.get("id") if existing else None
        attempt += 1
        idempotency_key = self._attempt_key(decision_id, actual_fingerprint, attempt)

        # Create new execution record
        exec_record = self.repo.create_adaptation_execution(
            project_id=project_id,
            decision_id=decision_id,
            action_type=selected_action,
            status=ExecutionStatus.APPROVED.value,
            idempotency_key=idempotency_key,
            evidence_fingerprint=actual_fingerprint,
            source_champion_version_id=str(champ_ver.get("id")),
            dataset_version_id=decision.get("dataset_version_id"),
            approved_by=str(user.id),
            approved_at=now_iso,
            rejection_reason=None,
        )

        self.repo.store_adaptation_audit_event(
            execution_id=exec_record["id"],
            project_id=project_id,
            event_type="APPROVED",
            performed_by=str(user.id),
            payload={
                "review_notes": review_notes,
                "action_type": selected_action,
                "attempt": attempt,
                "previous_execution_id": previous_execution_id,
            },
        )

        return exec_record

    def reject_recommendation(
        self,
        decision_id: str,
        user: AuthUser,
        rejection_reason: str,
        expected_fingerprint: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Explicitly rejects an adaptation recommendation with mandatory documented reason."""
        if not rejection_reason or not rejection_reason.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Rejection reason cannot be empty.",
            )

        decision = self.repo.get_by_id("policy_decisions", decision_id)
        if not decision:
            raise HTTPException(status_code=404, detail=f"Decision '{decision_id}' not found.")

        project_id = str(decision.get("project_id"))
        verify_project_ownership(project_id, user, required_role="editor")

        actual_fingerprint = decision.get("evidence_fingerprint", "")
        if expected_fingerprint and expected_fingerprint != actual_fingerprint:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"STALE_EVIDENCE_ERROR: Fingerprint mismatch.",
            )

        existing, attempt = self._latest_attempt(decision_id, actual_fingerprint)
        if existing and existing.get("status") in (ExecutionStatus.FAILED.value, ExecutionStatus.CANCELLED.value):
            # Closing a decision after a failed or cancelled attempt: record the rejection as a new attempt
            # so the earlier attempt keeps its own terminal status.
            existing = None
        elif existing and existing.get("status") == ExecutionStatus.REJECTED.value:
            return existing
        idempotency_key = self._attempt_key(decision_id, actual_fingerprint, attempt + (0 if existing else 1))

        if existing:
            prior_status = existing.get("status", ExecutionStatus.PENDING_APPROVAL.value)
            self._validate_transition(prior_status, ExecutionStatus.REJECTED.value)
            updated = self.repo.atomic_transition_adaptation_execution_status(
                execution_id=existing["id"],
                expected_prior_status=prior_status,
                new_status=ExecutionStatus.REJECTED.value,
                additional_updates={
                    "rejection_reason": rejection_reason.strip(),
                },
            )
            if not updated:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"CONCURRENT_MODIFICATION_ERROR: Execution '{existing['id']}' status conflict during rejection.",
                )
            self.repo.store_adaptation_audit_event(
                execution_id=existing["id"],
                project_id=project_id,
                event_type="REJECTED",
                performed_by=str(user.id),
                payload={"rejection_reason": rejection_reason.strip()},
            )
            return updated

        exec_record = self.repo.create_adaptation_execution(
            project_id=project_id,
            decision_id=decision_id,
            action_type=decision.get("selected_action", "SKIP"),
            status=ExecutionStatus.REJECTED.value,
            idempotency_key=idempotency_key,
            evidence_fingerprint=actual_fingerprint,
            source_champion_version_id=decision.get("model_version_id"),
            rejection_reason=rejection_reason.strip(),
        )

        self.repo.store_adaptation_audit_event(
            execution_id=exec_record["id"],
            project_id=project_id,
            event_type="REJECTED",
            performed_by=str(user.id),
            payload={"rejection_reason": rejection_reason.strip()},
        )

        return exec_record

    # --------------------------------------------------------------------------
    # 3. Execution Engine (Safe Candidate Training & Evaluation)
    # --------------------------------------------------------------------------

    def start_execution_job(
        self,
        execution_id: str,
        user: AuthUser,
    ) -> Dict[str, Any]:
        """Executes an approved adaptation job strictly adhering to safety and champion protection contracts."""
        job = self.repo.get_adaptation_execution(execution_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"Execution job '{execution_id}' not found.")

        project_id = str(job.get("project_id"))
        verify_project_ownership(project_id, user, required_role="editor")

        current_status = job.get("status")
        if current_status == ExecutionStatus.RUNNING.value:
            # Idempotent return for currently executing job
            return job

        self._validate_transition(current_status, ExecutionStatus.RUNNING.value)

        # Transition to RUNNING with atomic optimistic concurrency lock
        t_start = time.perf_counter()
        now_iso = datetime.now(timezone.utc).isoformat()
        updated_running = self.repo.atomic_transition_adaptation_execution_status(
            execution_id=execution_id,
            expected_prior_status=ExecutionStatus.APPROVED.value,
            new_status=ExecutionStatus.RUNNING.value,
            additional_updates={"started_at": now_iso},
        )
        if not updated_running:
            fresh_job = self.repo.get_adaptation_execution(execution_id)
            actual_status = fresh_job.get("status") if fresh_job else "UNKNOWN"
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"CONCURRENT_MODIFICATION_ERROR: Execution '{execution_id}' could not transition from APPROVED to RUNNING because current status is '{actual_status}'.",
            )

        self.repo.store_adaptation_audit_event(
            execution_id=execution_id,
            project_id=project_id,
            event_type="EXECUTION_STARTED",
            performed_by=str(user.id),
        )

        action_type = job.get("action_type")

        try:
            if action_type == "REUSE":
                return self._execute_reuse_action(job, user, t_start)
            elif action_type == "SKIP":
                return self._execute_skip_action(job, user, t_start)
            elif action_type == "UPDATE":
                return self._execute_update_action(job, user, t_start)
            elif action_type == "RETRAIN":
                return self._execute_retrain_action(job, user, t_start)
            else:
                raise ValueError(f"Unknown action type: '{action_type}'")

        except Exception as exc:
            duration_ms = round((time.perf_counter() - t_start) * 1000, 2)
            error_msg = f"Adaptation execution failed: {exc}"
            logger.error(error_msg, exc_info=True)

            self.repo.atomic_transition_adaptation_execution_status(
                execution_id=execution_id,
                expected_prior_status=ExecutionStatus.RUNNING.value,
                new_status=ExecutionStatus.FAILED.value,
                additional_updates={
                    "error_details": str(exc),
                    "execution_duration_ms": duration_ms,
                },
            )
            self.repo.store_adaptation_audit_event(
                execution_id=execution_id,
                project_id=project_id,
                event_type="EXECUTION_FAILED",
                performed_by=str(user.id),
                payload={"error": str(exc)},
            )
            job = self.repo.get_adaptation_execution(execution_id)
            return job

    # --------------------------------------------------------------------------
    # Sub-actions
    # --------------------------------------------------------------------------

    def _execute_reuse_action(
        self,
        job: Dict[str, Any],
        user: AuthUser,
        t_start: float,
    ) -> Dict[str, Any]:
        """REUSE (protocol v1.1): validate switching to an eligible historical champion.

        Re-verifies the target selected by the decision, then evaluates it head-to-head against the
        current champion on the labelled triggering batch with the frozen multi-metric gate. The switch
        itself is the separate, approved, atomic promotion step; nothing is promoted here.
        """
        exec_id = str(job["id"])
        project_id = str(job["project_id"])
        decision = self.repo.get_by_id("policy_decisions", str(job["decision_id"])) or {}
        snapshot = decision.get("evidence_snapshot") or {}
        target_id = snapshot.get("reuse_target_model_version_id")
        if not target_id:
            raise RuntimeError(
                "LEGACY_DECISION_SEMANTICS: This REUSE decision predates policy v1.1 (where REUSE meant 'keep the "
                "champion') and names no historical model. Re-evaluate the monitoring run."
            )

        champ_tuple = self.repo.get_champion_model_version(project_id)
        if not champ_tuple:
            raise RuntimeError(f"CHAMPION_RESOLUTION_FAILED: No active champion for project '{project_id}'.")
        _, champ_ver = champ_tuple
        target_ver = self.repo.get_by_id("model_versions", str(target_id))
        if not target_ver or str(target_ver.get("project_id")) != project_id:
            raise RuntimeError("REUSE_TARGET_INVALID: Historical model version not found in this project.")
        if target_ver.get("is_champion") or target_ver.get("status") == "rejected":
            raise RuntimeError(f"REUSE_TARGET_INELIGIBLE: Target status is '{target_ver.get('status')}'.")

        champ_ref = self.repo.get_reference_state(project_id, model_version_id=str(champ_ver["id"]))
        target_ref = self.repo.get_reference_state(project_id, model_version_id=str(target_id))
        if not champ_ref or not target_ref:
            raise RuntimeError("REUSE_TARGET_INELIGIBLE: Champion or historical model has no recorded reference state.")
        features = list((champ_ref.get("feature_schema") or {}).get("features", []))
        classes = [str(c) for c in ((champ_ref.get("metadata") or {}).get("target_classes") or [])]
        target_classes = [str(c) for c in ((target_ref.get("metadata") or {}).get("target_classes") or [])]
        if features != list((target_ref.get("feature_schema") or {}).get("features", [])) or not classes or classes != target_classes:
            raise RuntimeError("REUSE_TARGET_INELIGIBLE: Feature schema or class encoding differs from the champion.")

        run = self.repo.get_by_id("monitoring_runs", str(decision.get("monitoring_run_id"))) or {}
        batch_df, batch_reason = monitoring_service.load_batch_dataframe(
            (run.get("calculation_config") or {}).get("batch_source")
        )
        if batch_df is None:
            raise RuntimeError(f"DATASET_RESOLUTION_FAILED: {batch_reason}")
        target_col = champ_ref.get("target_column")

        def _load(ver: Dict[str, Any], ref: Dict[str, Any]) -> Tuple[Any, Any]:
            return (
                safe_load_artifact(ver.get("storage_path")),
                safe_load_artifact(ver.get("preprocessor_path") or ref.get("preprocessor_path")),
            )

        champ_model, champ_prep = _load(champ_ver, champ_ref)
        target_model, target_prep = _load(target_ver, target_ref)

        encoded, label_status = _encode_labels(batch_df[target_col], classes, champ_model)
        if encoded is None:
            raise RuntimeError(f"REUSE_EVALUATION_FAILED: Batch labels unusable ({label_status}).")
        mask = ~np.isnan(encoded)
        X_eval = batch_df.loc[mask, features]
        y_eval = encoded[mask].astype(int)
        champ_preds = champ_model.predict(champ_prep.transform(X_eval))
        target_preds = target_model.predict(target_prep.transform(X_eval))

        project = self.repo.get_by_id("projects", project_id) or {}
        cfg_dict = (project.get("settings") or {}).get("evaluation_policy_config") or {}
        policy_config = MultiMetricPolicyConfig(
            policy_version="multi_metric_v1",
            margin_threshold=float(cfg_dict.get("margin_threshold", 0.0100)),
            accuracy_epsilon=float(cfg_dict.get("accuracy_epsilon", 0.0100)),
            recall_epsilon=float(cfg_dict.get("recall_epsilon", 0.0300)),
            precision_epsilon=float(cfg_dict.get("precision_epsilon", 0.0300)),
            bootstrap_b=int(cfg_dict.get("bootstrap_b", 1000)),
            confidence_level=float(cfg_dict.get("confidence_level", 0.95)),
            seed=int(cfg_dict.get("seed", 42)),
            min_holdout_samples=int(cfg_dict.get("min_holdout_samples", 20)),
            min_class_support=int(cfg_dict.get("min_class_support", 5)),
        )
        eval_res = MultiMetricEvaluationPolicy(config=policy_config).evaluate(
            y_true=y_eval, y_pred_candidate=target_preds, y_pred_incumbent=champ_preds,
        )
        self.repo.store_candidate_validation(
            execution_id=exec_id,
            candidate_model_version_id=str(target_id),
            baseline_model_version_id=str(champ_ver["id"]),
            candidate_score=eval_res.candidate_metrics.get("macro_f1"),
            incumbent_score=eval_res.baseline_metrics.get("macro_f1"),
            gain=eval_res.primary_metric_gain,
            passed=eval_res.passed,
            margin_threshold=policy_config.margin_threshold,
            rejection_reasons=eval_res.rejection_reasons,
            candidate_metrics=eval_res.candidate_metrics,
            baseline_metrics={**eval_res.baseline_metrics, "evaluation_mode": "REUSE_LABELLED_BATCH"},
        )
        self.repo.store_adaptation_audit_event(
            execution_id=exec_id,
            project_id=project_id,
            event_type="CANDIDATE_VALIDATION_PASSED" if eval_res.passed else "CANDIDATE_VALIDATION_FAILED",
            performed_by=str(user.id),
            payload={
                "action": "REUSE",
                "candidate_model_version_id": str(target_id),
                "gain": eval_res.primary_metric_gain,
                "terminal_outcome": eval_res.terminal_outcome,
                "rejection_reasons": eval_res.rejection_reasons,
                "policy_version": policy_config.policy_version,
            },
        )

        metrics = {
            "action": "REUSE",
            "candidate_trained": False,
            "candidate_model_version_id": str(target_id),
            "evaluation_mode": "REUSE_LABELLED_BATCH",
            "evaluated_samples": int(len(y_eval)),
            "gain": eval_res.primary_metric_gain,
            "passed_validation": eval_res.passed,
            "rejection_reasons": eval_res.rejection_reasons,
            "champion_promoted": False,  # switching is the separate approved promotion step
        }
        duration_ms = round((time.perf_counter() - t_start) * 1000, 2)
        updated = self.repo.atomic_transition_adaptation_execution_status(
            execution_id=exec_id,
            expected_prior_status=ExecutionStatus.RUNNING.value,
            new_status=ExecutionStatus.SUCCEEDED.value,
            additional_updates={
                "candidate_model_version_id": str(target_id),
                "execution_metrics": metrics,
                "execution_duration_ms": duration_ms,
            },
        )
        self.repo.store_adaptation_audit_event(
            execution_id=exec_id,
            project_id=project_id,
            event_type="EXECUTION_SUCCEEDED",
            performed_by=str(user.id),
            payload=metrics,
        )
        return updated

    def _execute_skip_action(
        self,
        job: Dict[str, Any],
        user: AuthUser,
        t_start: float,
    ) -> Dict[str, Any]:
        """SKIP: Rejected execution with structured reason."""
        duration_ms = round((time.perf_counter() - t_start) * 1000, 2)
        exec_id = str(job["id"])
        project_id = str(job["project_id"])

        updated = self.repo.atomic_transition_adaptation_execution_status(
            execution_id=exec_id,
            expected_prior_status=ExecutionStatus.RUNNING.value,
            new_status=ExecutionStatus.FAILED.value,
            additional_updates={
                "error_details": "EXECUTION_INELIGIBLE_FOR_SKIP: Cannot execute a recommendation with action SKIP.",
                "execution_duration_ms": duration_ms,
            },
        )
        self.repo.store_adaptation_audit_event(
            execution_id=exec_id,
            project_id=project_id,
            event_type="EXECUTION_FAILED",
            performed_by=str(user.id),
            payload={"reason": "EXECUTION_INELIGIBLE_FOR_SKIP"},
        )
        return updated

    def _execute_update_action(
        self,
        job: Dict[str, Any],
        user: AuthUser,
        t_start: float,
    ) -> Dict[str, Any]:
        """UPDATE: Incremental model update via partial_fit only. Fails fast if unsupported."""
        exec_id = str(job["id"])
        project_id = str(job["project_id"])
        duration_ms = round((time.perf_counter() - t_start) * 1000, 2)

        # Retrieve champion model
        champ_tuple = self.repo.get_champion_model_version(project_id)
        if not champ_tuple:
            raise RuntimeError(f"No active champion model found for project '{project_id}'.")
        model_rec, champ_ver = champ_tuple

        model_type = champ_ver.get("algorithm", "random_forest")
        model_storage_path = champ_ver.get("storage_path") or champ_ver.get("model_artifact_path")

        # Load fitted model artifact
        if not model_storage_path or not ensure_local(model_storage_path).exists():
            raise FileNotFoundError(f"Champion artifact file not found at '{model_storage_path}'.")

        fitted_model = safe_load_artifact(model_storage_path)

        # Inspect if model genuinely supports partial_fit
        if not hasattr(fitted_model, "partial_fit"):
            error_reason = (
                f"UNSUPPORTED_INCREMENTAL_MODEL: Incumbent model '{model_type}' ({fitted_model.__class__.__name__}) "
                f"does not implement 'partial_fit'. Incremental updates cannot be performed. "
                f"Full retraining fallback is prohibited without separate policy approval."
            )
            updated = self.repo.atomic_transition_adaptation_execution_status(
                execution_id=exec_id,
                expected_prior_status=ExecutionStatus.RUNNING.value,
                new_status=ExecutionStatus.FAILED.value,
                additional_updates={
                    "error_details": error_reason,
                    "execution_duration_ms": duration_ms,
                },
            )
            self.repo.store_adaptation_audit_event(
                execution_id=exec_id,
                project_id=project_id,
                event_type="EXECUTION_FAILED",
                performed_by=str(user.id),
                payload={"error_reason": error_reason, "model_type": model_type},
            )
            return updated

        # If partial_fit is supported, execute online update (for supported online algorithms)
        # Note: In current standard AMDA pipeline, tree models and standard logistic regression do not support partial_fit.
        # But if an SGD or online model is registered, it executes here.
        raise NotImplementedError("Online incremental training for SGD models is configured under research protocol.")

    def _execute_retrain_action(
        self,
        job: Dict[str, Any],
        user: AuthUser,
        t_start: float,
    ) -> Dict[str, Any]:
        """RETRAIN: Retrains a candidate model on the authorized dataset and validates against incumbent champion."""
        exec_id = str(job["id"])
        project_id = str(job["project_id"])

        # 1. Resolve dataset
        decision = self.repo.get_by_id("policy_decisions", str(job["decision_id"]))
        monitoring_run_id = decision.get("monitoring_run_id") if decision else None

        df, target_col, dataset_version_id, training_source = self._build_retrain_dataset(
            project_id, monitoring_run_id, exec_id
        )

        # 2. Resolve incumbent champion
        champ_tuple = self.repo.get_champion_model_version(project_id)
        if not champ_tuple:
            raise RuntimeError(f"CHAMPION_RESOLUTION_FAILED: No active champion model found for project '{project_id}'.")
        model_rec, champ_ver = champ_tuple
        model_type = champ_ver.get("algorithm", "random_forest")

        # 3. Clean and prepare data strictly avoiding leakage
        cleaned_df, clean_log = clean_dataset_tool(
            df=df,
            target_col=target_col,
            missing_strategy="median",
            drop_duplicates=True,
            step_index=1,
            impute_in_pipeline=True,
        )

        X, y, feature_names, target_classes, prep_log = preprocess_features_tool(
            df=cleaned_df,
            target_col=target_col,
            scaling="standard",
            step_index=2,
        )

        # Split: Train / Val / Test with preprocessor fit strictly on Train partition
        seed = 42
        X_train, y_train, X_val, y_val, X_test, y_test, baseline_profile, split_log = transform_and_split_tool(
            X=X,
            y=y,
            feature_names=feature_names,
            test_size=0.2,
            val_size=0.1,
            seed=seed,
            scaling="standard",
            missing_strategy="median",
            project_name=f"proj_{project_id}",
            project_id=project_id,
            step_index=3,
        )
        fitted_preprocessor = split_log.details.get("preprocessor_obj")
        X_test_raw = split_log.details.get("X_test_raw")

        # 4. Train candidate model on train partition
        model, candidate_metrics, feature_importances, confusion_mat, train_log = train_supervised_model_tool(
            X_train=X_train,
            y_train=y_train,
            X_val=X_val,
            y_val=y_val,
            X_test=X_test,
            y_test=y_test,
            model_type=model_type,
            feature_names=feature_names,
            target_classes=target_classes,
            seed=seed,
            step_index=4,
            project_id=project_id,
            project_name=f"proj_{project_id}",
            user_id=str(user.id),
            register_as_champion=False,  # a RETRAIN result is a candidate until promoted
            # Reuse the champion's cross-validated hyperparameters: tuning runs once, in the initial AutoML training
            hyperparameters=((champ_ver.get("hyperparameters") or {}).get("tuned_params") or None),
        )

        cand_macro_f1 = float(candidate_metrics.get("macro_f1", 0.0))
        cand_acc = float(candidate_metrics.get("accuracy", 0.0))

        # 5. Strict Fail-Closed Head-to-Head Incumbent Champion Evaluation on Identical Holdout (DEF-EXEC-02)
        # Required Behavior:
        # - Never substitute historical database metrics for fresh incumbent evaluation.
        # - Never substitute benchmark, synthetic, default, or another project's artifact.
        # - Fail closed with an explicit stable error if incumbent model/preprocessor cannot be loaded or evaluated.
        # - Evaluate both candidate and incumbent on identical raw holdout rows (X_test_raw, y_test) without refitting.
        # Both models predict label-encoded indices; comparing them is only valid if the encodings agree
        champ_ref_state = self.repo.get_reference_state(project_id, model_version_id=str(champ_ver.get("id")))
        champ_classes = ((champ_ref_state or {}).get("metadata") or {}).get("target_classes")
        if champ_classes and [str(c) for c in champ_classes] != [str(c) for c in target_classes]:
            raise RuntimeError(
                f"INCUMBENT_EVALUATION_FAILED: Class encoding mismatch between incumbent {champ_classes} "
                f"and retraining data {target_classes}; head-to-head evaluation would be invalid."
            )

        champ_storage_path = champ_ver.get("storage_path") or champ_ver.get("model_artifact_path")
        if not champ_storage_path or not ensure_local(champ_storage_path).exists():
            raise RuntimeError(
                f"INCUMBENT_EVALUATION_FAILED: Incumbent champion model artifact file not found on disk at '{champ_storage_path}'."
            )

        try:
            champ_model = safe_load_artifact(champ_storage_path)
        except Exception as load_err:
            raise RuntimeError(
                f"INCUMBENT_EVALUATION_FAILED: Incumbent champion model artifact could not be loaded from '{champ_storage_path}': {load_err}"
            )

        champ_prep_path = ensure_local(Path(champ_storage_path).parent / "preprocessor.joblib")
        if not champ_prep_path.exists():
            raise RuntimeError(
                f"INCUMBENT_EVALUATION_FAILED: Incumbent champion preprocessor artifact file not found on disk at '{champ_prep_path}'."
            )

        try:
            champ_prep = safe_load_artifact(champ_prep_path)
        except Exception as prep_load_err:
            raise RuntimeError(
                f"INCUMBENT_EVALUATION_FAILED: Incumbent champion preprocessor artifact could not be loaded from '{champ_prep_path}': {prep_load_err}"
            )

        # Incumbent preprocessor must implement 'transform'
        if not hasattr(champ_prep, "transform"):
            raise RuntimeError(
                f"INCUMBENT_EVALUATION_FAILED: Incumbent champion preprocessor ({champ_prep.__class__.__name__}) is incompatible (lacks 'transform' method)."
            )

        # Transform raw test partition using champion's own preprocessor without refitting
        try:
            X_test_champ = champ_prep.transform(X_test_raw)
        except Exception as prep_transform_err:
            raise RuntimeError(
                f"INCUMBENT_EVALUATION_FAILED: Incumbent champion preprocessor transformation failed on holdout partition: {prep_transform_err}"
            )

        if not hasattr(champ_model, "predict"):
            raise RuntimeError(
                f"INCUMBENT_EVALUATION_FAILED: Incumbent champion model object ({champ_model.__class__.__name__}) lacks 'predict' method."
            )

        try:
            champ_preds = champ_model.predict(X_test_champ)
            champ_eval_macro_f1 = float(f1_score(y_test, champ_preds, average="macro", zero_division=0))
            champ_eval_acc = float(accuracy_score(y_test, champ_preds))
        except Exception as pred_err:
            raise RuntimeError(
                f"INCUMBENT_EVALUATION_FAILED: Incumbent champion prediction or evaluation failed on holdout partition: {pred_err}"
            )

        effective_champ_score = champ_eval_macro_f1
        effective_champ_acc = champ_eval_acc
        evaluation_mode = "HEAD_TO_HEAD_HOLDOUT"

        logger.info(
            f"Strict head-to-head holdout evaluation succeeded: Candidate F1={cand_macro_f1:.4f}, "
            f"Incumbent F1={effective_champ_score:.4f} on {len(y_test)} holdout rows."
        )

        # 6. Register candidate in Model Registry as 'candidate' (NOT active!)
        clean_model_name = f"candidate_{model_rec.get('name', 'model')}"
        reg_model = self.registry.register_model(
            model_name=clean_model_name,
            model_obj=model,
            preprocessor_obj=fitted_preprocessor if fitted_preprocessor is not None else model,
            metrics=candidate_metrics,
            feature_schema={"features": feature_names, "target": target_col},
            task_type="binary_classification",
            status="candidate",
            parent_version_id=str(champ_ver.get("id")),
            project_id=project_id,
            user_id=str(user.id),
        )

        # Register candidate model_version record in database with is_champion=False
        # Version numbers must be unique per model_id (UNIQUE(model_id, version_number) in schema);
        # the registry numbers candidates under a separate name, so derive the DB version here.
        existing_versions = self.repo.select("model_versions", filters={"model_id": str(model_rec["id"])})
        next_db_version = max((int(v.get("version_number") or 0) for v in existing_versions), default=0) + 1
        cand_hashes = reg_model.artifact_hashes or {}
        cand_mv = self.repo.create_model_version(
            model_id=str(model_rec["id"]),
            version_number=next_db_version,
            storage_path=reg_model.artifact_path,
            algorithm=model_type,
            hyperparameters={
                "seed": seed,
                "adaptation_action": "RETRAIN",
                "training_source": {k: training_source[k] for k in ("path", "sha256")},
                "training_composition": training_source.get("components", {}),
                # Inherited from the champion, so every later RETRAIN keeps the tuned values
                "tuned_params": (champ_ver.get("hyperparameters") or {}).get("tuned_params") or {},
            },
            metrics=candidate_metrics,
            is_champion=False,  # ALWAYS False in Stage 4.2!
            dataset_version_id=dataset_version_id,
            status="candidate",
            preprocessor_path=reg_model.preprocessor_path,
            preprocessor_artifact_hash=cand_hashes.get(Path(reg_model.preprocessor_path).name),
        )
        cand_model_version_id = str(cand_mv["id"])

        # The candidate carries its own reference state (its exact training set); it becomes the
        # monitoring reference only if the candidate is promoted (protocol v1.1, U9; fixes G38)
        self.repo.store_reference_state(
            project_id=project_id,
            model_version_id=cand_model_version_id,
            model_id=str(model_rec["id"]),
            dataset_id=training_source.get("dataset_id"),
            dataset_version_id=dataset_version_id,
            target_column=target_col,
            task_type="binary_classification" if len(target_classes) <= 2 else "multiclass_classification",
            feature_schema={"features": feature_names, "feature_count": len(feature_names)},
            summary_stats=baseline_profile,
            preprocessor_path=reg_model.preprocessor_path,
            model_artifact_path=reg_model.artifact_path,
            sample_count=int(X_train.shape[0]),
            metadata={
                "reference_source": {k: training_source[k] for k in ("type", "path", "sha256")},
                "training_composition": training_source.get("components", {}),
                "target_classes": list(target_classes),
                "seed": seed,
                "model_type": model_type,
                "role": "retrain_candidate_reference",
            },
        )
        self.repo.store_monitoring_window(
            model_version_id=cand_model_version_id,
            window_type="reference",
            sample_count=int(X_train.shape[0]),
            start_idx=0,
            end_idx=int(X_train.shape[0]),
            project_id=project_id,
            summary_stats=baseline_profile,
        )

        # 7. Candidate Multi-Metric Validation Policy Gate (Stage 4.3.3 DEF-AUDIT-01)
        # Evaluates candidate and incumbent on identical holdout observations without refitting preprocessors.
        # Enforces Macro-F1 improvement, paired bootstrap CI_lower > 0, accuracy floor, per-class recall floor,
        # and macro-precision floor.
        cand_preds = model.predict(X_test)

        # Retrieve project settings if specific evaluation policy thresholds are configured
        project = self.repo.get_by_id("projects", project_id)
        proj_settings = (project.get("settings") or {}) if project else {}
        policy_cfg_dict = proj_settings.get("evaluation_policy_config") or {}

        policy_config = MultiMetricPolicyConfig(
            policy_version="multi_metric_v1",
            margin_threshold=float(policy_cfg_dict.get("margin_threshold", 0.0100)),
            accuracy_epsilon=float(policy_cfg_dict.get("accuracy_epsilon", 0.0100)),
            recall_epsilon=float(policy_cfg_dict.get("recall_epsilon", 0.0300)),
            precision_epsilon=float(policy_cfg_dict.get("precision_epsilon", 0.0300)),
            bootstrap_b=int(policy_cfg_dict.get("bootstrap_b", 1000)),
            confidence_level=float(policy_cfg_dict.get("confidence_level", 0.95)),
            seed=int(policy_cfg_dict.get("seed", 42)),
            min_holdout_samples=int(policy_cfg_dict.get("min_holdout_samples", 20)),
            min_class_support=int(policy_cfg_dict.get("min_class_support", 5)),
        )
        evaluator = MultiMetricEvaluationPolicy(config=policy_config)
        eval_res = evaluator.evaluate(
            y_true=y_test,
            y_pred_candidate=cand_preds,
            y_pred_incumbent=champ_preds,
        )

        gain = eval_res.primary_metric_gain
        acc_gain = round(
            float(eval_res.candidate_metrics.get("accuracy", 0.0) - eval_res.baseline_metrics.get("accuracy", 0.0)),
            4,
        )
        passed = eval_res.passed
        rejection_reasons = eval_res.rejection_reasons

        # Persist full multi-metric validation record
        val_rec = self.repo.store_candidate_validation(
            execution_id=exec_id,
            candidate_model_version_id=cand_model_version_id,
            baseline_model_version_id=str(champ_ver["id"]),
            candidate_score=eval_res.candidate_metrics.get("macro_f1", cand_macro_f1),
            incumbent_score=eval_res.baseline_metrics.get("macro_f1", effective_champ_score),
            gain=gain,
            passed=passed,
            margin_threshold=policy_config.margin_threshold,
            rejection_reasons=rejection_reasons,
            candidate_metrics=eval_res.candidate_metrics,
            baseline_metrics={
                **eval_res.baseline_metrics,
                "evaluation_mode": evaluation_mode,
            },
        )

        if not passed:
            # Mark candidate rejected in model registry and model_versions
            self.registry.set_status(reg_model.model_id, "rejected")
            self.repo.update("model_versions", cand_model_version_id, {"status": "rejected"})
            self.repo.store_adaptation_audit_event(
                execution_id=exec_id,
                project_id=project_id,
                event_type="CANDIDATE_VALIDATION_FAILED",
                performed_by=str(user.id),
                payload={
                    "gain": gain,
                    "terminal_outcome": eval_res.terminal_outcome,
                    "rejection_reasons": rejection_reasons,
                    "policy_version": policy_config.policy_version,
                },
            )
        else:
            self.repo.store_adaptation_audit_event(
                execution_id=exec_id,
                project_id=project_id,
                event_type="CANDIDATE_VALIDATION_PASSED",
                performed_by=str(user.id),
                payload={
                    "gain": gain,
                    "terminal_outcome": eval_res.terminal_outcome,
                    "candidate_model_version_id": cand_model_version_id,
                    "policy_version": policy_config.policy_version,
                },
            )

        duration_ms = round((time.perf_counter() - t_start) * 1000, 2)

        # Update execution job with atomic conditional status update
        exec_metrics = {
            "action": "RETRAIN",
            "candidate_trained": True,
            "candidate_model_version_id": cand_model_version_id,
            "candidate_artifact_path": reg_model.artifact_path,
            "candidate_metrics": candidate_metrics,
            "incumbent_score": effective_champ_score,
            "candidate_score": cand_macro_f1,
            "gain": gain,
            "accuracy_gain": acc_gain,
            "evaluation_mode": evaluation_mode,
            "passed_validation": passed,
            "rejection_reasons": rejection_reasons,
            "champion_promoted": False,  # Strict Stage 4.2 guarantee!
        }

        updated = self.repo.atomic_transition_adaptation_execution_status(
            execution_id=exec_id,
            expected_prior_status=ExecutionStatus.RUNNING.value,
            new_status=ExecutionStatus.SUCCEEDED.value,
            additional_updates={
                "candidate_model_version_id": cand_model_version_id,
                "execution_metrics": exec_metrics,
                "execution_duration_ms": duration_ms,
            },
        )

        self.repo.store_adaptation_audit_event(
            execution_id=exec_id,
            project_id=project_id,
            event_type="EXECUTION_SUCCEEDED",
            performed_by=str(user.id),
            payload=exec_metrics,
        )

        return updated

    def _build_retrain_dataset(
        self,
        project_id: str,
        monitoring_run_id: Optional[str],
        exec_id: str,
    ) -> Tuple[pd.DataFrame, str, Optional[str], Dict[str, Any]]:
        """Training set for RETRAIN = the labelled rows of the triggering batch only (window).

        Protocol v1.1 amendment U13 (replaces U9's reference UNION batch). The candidate is trained and
        gate-tested on the new regime only: the transform split holds out batch rows, so neither the old
        regime nor rows the champion was trained on enter the gate's holdout. The batch becomes the
        candidate's reference. The old regime remains recoverable through REUSE of the archived champion.
        The set is written once, fingerprinted and registered as a dataset version. Fails closed.
        """
        champ_tuple = self.repo.get_champion_model_version(project_id)
        if not champ_tuple:
            raise RuntimeError(f"CHAMPION_RESOLUTION_FAILED: No active champion model found for project '{project_id}'.")
        _, champ_ver = champ_tuple
        ref_state = self.repo.get_reference_state(project_id, model_version_id=str(champ_ver["id"]))
        if not ref_state:
            raise RuntimeError("DATASET_RESOLUTION_FAILED: Champion has no reference state.")
        target_col = ref_state.get("target_column")
        features = list((ref_state.get("feature_schema") or {}).get("features", []))

        run = self.repo.get_by_id("monitoring_runs", str(monitoring_run_id)) if monitoring_run_id else None
        batch_source = ((run or {}).get("calculation_config") or {}).get("batch_source")
        batch_df, batch_reason = monitoring_service.load_batch_dataframe(batch_source)
        if batch_df is None:
            raise RuntimeError(f"DATASET_RESOLUTION_FAILED: {batch_reason}")

        columns = features + [target_col]
        missing = [c for c in columns if c not in batch_df.columns]
        if missing:
            raise RuntimeError(f"DATASET_RESOLUTION_FAILED: batch data lacks the champion's columns {missing[:10]}.")
        batch_labelled = batch_df.loc[batch_df[target_col].notna(), columns]
        if batch_labelled.empty:
            raise RuntimeError("DATASET_RESOLUTION_FAILED: Triggering batch has no labelled rows.")
        combined = batch_labelled.reset_index(drop=True)

        out_dir = (Path("data/uploads") / str(project_id)).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"retrain_{exec_id}.csv"
        combined.to_csv(out_path, index=False)
        persist(out_path)  # durable before it is registered as the candidate's training data
        sha = file_sha256(out_path)

        ds = self.repo.register_dataset(
            project_id=project_id,
            name=f"retrain_{exec_id}",
            task_type="binary_classification",
            target_column=target_col,
        )
        dv = self.repo.create_dataset_version(
            dataset_id=str(ds["id"]),
            version_number=1,
            row_count=len(combined),
            column_count=len(columns),
            sha256_hash=sha,
            storage_path=str(out_path),
            feature_names=features,
        )
        training_source = {
            "type": "upload",
            "path": str(out_path),
            "sha256": sha,
            "dataset_id": str(ds["id"]),
            "components": {
                "training_rule": "window_v1 (U13): labelled batch only",
                "previous_reference": (ref_state.get("metadata") or {}).get("reference_source"),
                "reference_rows": 0,
                "batch": batch_source,
                "batch_labelled_rows": int(len(batch_labelled)),
                "monitoring_run_id": str(monitoring_run_id),
            },
        }
        return combined, target_col, str(dv.get("id", "")), training_source

    def _resolve_retrain_dataset(
        self,
        project_id: str,
        monitoring_run_id: Optional[str],
        user: AuthUser,
    ) -> Tuple[pd.DataFrame, str, Optional[str]]:
        """Resolves training dataset for project with authorization checks."""
        # 1. Check monitoring run dataset first (streaming/batch data that triggered adaptation)
        if monitoring_run_id:
            mrun = self.repo.get_by_id("monitoring_runs", monitoring_run_id)
            if mrun:
                snap = mrun.get("summary_snapshot", {})
                file_path = snap.get("current_dataset_path")
                local_file = ensure_local(file_path) if file_path else None
                if local_file is not None and local_file.exists():
                    df = pd.read_csv(local_file)
                    target_col = snap.get("target_column") or "churn"
                    return df, target_col, None

        # 2. Check registered dataset versions in project
        datasets = self.repo.select("datasets", filters={"project_id": project_id})
        for ds in datasets:
            dvs = self.repo.select("dataset_versions", filters={"dataset_id": str(ds["id"])})
            if dvs:
                latest_dv = sorted(dvs, key=lambda x: x.get("version_number", 0), reverse=True)[0]
                storage_path = latest_dv.get("storage_path")
                local_file = ensure_local(storage_path) if storage_path else None
                if local_file is not None and local_file.exists():
                    df = pd.read_csv(local_file) if storage_path.endswith(".csv") else pd.read_parquet(local_file)
                    target_col = ds.get("target_column", "churn")
                    return df, target_col, str(latest_dv["id"])

        # Fail closed: No silent fallback to sample datasets (DEF-EXEC-01)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"DATASET_RESOLUTION_FAILED: No authorized training dataset found for project '{project_id}'.",
        )

    # --------------------------------------------------------------------------
    # 4. Job Inspection and Cancellation
    # --------------------------------------------------------------------------

    def get_execution_job(self, execution_id: str, user: AuthUser) -> Dict[str, Any]:
        """Retrieves execution job details with tenant ownership check."""
        job = self.repo.get_adaptation_execution(execution_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"Execution job '{execution_id}' not found.")

        project_id = str(job.get("project_id"))
        verify_project_ownership(project_id, user, required_role="viewer")

        # Attach validation results if available
        validations = self.repo.get_candidate_validations(execution_id)
        job_copy = dict(job)
        job_copy["validations"] = validations
        return job_copy

    def list_project_executions(self, project_id: str, user: AuthUser) -> List[Dict[str, Any]]:
        """Lists all execution jobs for the project."""
        verify_project_ownership(project_id, user, required_role="viewer")
        jobs = self.repo.list_adaptation_executions(project_id)
        # Sort descending by creation
        return sorted(jobs, key=lambda x: x.get("created_at", ""), reverse=True)

    def cancel_execution_job(self, execution_id: str, user: AuthUser) -> Dict[str, Any]:
        """Requests cancellation of an unstarted or queued execution job."""
        job = self.repo.get_adaptation_execution(execution_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"Execution job '{execution_id}' not found.")

        project_id = str(job.get("project_id"))
        verify_project_ownership(project_id, user, required_role="editor")

        current_status = job.get("status")
        self._validate_transition(current_status, ExecutionStatus.CANCELLED.value)

        now_iso = datetime.now(timezone.utc).isoformat()
        updated = self.repo.atomic_transition_adaptation_execution_status(
            execution_id=execution_id,
            expected_prior_status=current_status,
            new_status=ExecutionStatus.CANCELLED.value,
            additional_updates={"updated_at": now_iso},
        )
        if not updated:
            fresh_job = self.repo.get_adaptation_execution(execution_id)
            actual_status = fresh_job.get("status") if fresh_job else "UNKNOWN"
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"CONCURRENT_MODIFICATION_ERROR: Execution '{execution_id}' could not be cancelled because current status is '{actual_status}'.",
            )
        self.repo.store_adaptation_audit_event(
            execution_id=execution_id,
            project_id=project_id,
            event_type="CANCELLED",
            performed_by=str(user.id),
        )
        return updated


# Global singleton instance
adaptation_execution_service = AdaptationExecutionService()
