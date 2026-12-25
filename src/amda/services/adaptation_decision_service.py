"""AMDA Operational Adaptation Decision Engine (Stage 4.1).

Deterministic, project-isolated, audit-logged adaptation decisioning layer.
Consumes authoritative persisted monitoring evidence and produces exactly one of:
- REUSE:   retain incumbent champion and continue using it.
- UPDATE:  recommend incremental update workflow (infeasible for non-incremental models).
- RETRAIN: recommend fresh training workflow when evidence and policy justify it.
- SKIP:    fail closed when evidence is incomplete, invalid, unauthorized, or ineligible.

Non-negotiable invariants:
1. 100% deterministic code; zero LLM dependency in decision evaluation.
2. Decisions are recommendation-only; no retraining, weight update, or promotion is executed.
3. Strict tenant isolation scoped to authenticated user and owned project.
4. Idempotent evaluation: identical evidence and policy version return identical records.
"""

from __future__ import annotations
import os
import uuid
import hashlib
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple, Literal
from datetime import datetime, timezone
from pydantic import BaseModel, Field
from fastapi import HTTPException, status

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

from ..persistence.repository import AMDARepository
from ..api.security import AuthUser, verify_project_ownership
from ..models.artifacts import safe_load_artifact
from ..storage import ensure_local
from ..monitoring.calibration import calibrated_severity_thresholds
from ..policy.amda_policy import (
    POLICY_VERSION,
    DecisionState,
    HistoricalCandidate,
    decide,
    load_policy_config,
)
from .monitoring_service import monitoring_service, _encode_labels
from .action_outcomes import recovery_evidence
from .candidate_evaluation_policy import bootstrap_gain

logger = logging.getLogger("amda.services.adaptation_decision")

DecisionAction = Literal["REUSE", "UPDATE", "RETRAIN", "SKIP"]


class OperationalDecisionResult(BaseModel):
    """Structured, machine-readable operational adaptation decision."""
    id: str
    project_id: str
    monitoring_run_id: str
    model_id: Optional[str] = None
    model_version_id: Optional[str] = None
    reference_state_id: Optional[str] = None
    selected_action: DecisionAction
    decision_reason: str
    reason_codes: List[str]
    feasible_actions: List[str]
    rejected_reasons: Dict[str, str]
    evidence_snapshot: Dict[str, Any]
    policy_version: str
    evidence_fingerprint: str
    execution_status: str = "NOT_EXECUTED"
    created_at: str

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class AdaptationDecisionService:
    """Deterministic Operational Adaptation Decision Service."""

    def __init__(self, repo: Optional[AMDARepository] = None):
        self.repo = repo or AMDARepository()
        self.policy_config = load_policy_config()

    def _validate_artifact_path(
        self,
        raw_path: Optional[str],
        project_id: str,
        artifact_name: str = "model",
    ) -> Tuple[bool, str]:
        """Strictly validates physical model or preprocessor artifact path (DEF-01).
        
        Fails closed on missing, empty, malformed, non-existent, or cross-project paths.
        Never treats Path('') or cwd as evidence that an artifact exists.
        """
        if raw_path is None or not isinstance(raw_path, (str, Path)):
            return False, f"Champion {artifact_name} artifact path is missing or null."

        clean_str = str(raw_path).strip()
        if not clean_str or clean_str in (".", "./", "..", "/"):
            return False, f"Champion {artifact_name} artifact path '{clean_str}' is empty or invalid."

        try:
            # Fetched from durable storage when missing on this server; legacy paths map to this server's roots
            resolved = ensure_local(clean_str).resolve()
        except Exception as e:
            return False, f"Champion {artifact_name} artifact path '{clean_str}' could not be resolved: {e}"

        # Never allow root or current workspace directory to be treated as an artifact file
        if resolved == Path.cwd().resolve() or resolved == Path("/"):
            return False, f"Champion {artifact_name} artifact path cannot resolve to root or workspace directory."

        if not resolved.exists():
            return False, f"Champion {artifact_name} artifact not found on disk at '{clean_str}'."

        # Cross-project boundary enforcement:
        # If the path contains an explicit project isolation subfolder (e.g., artifacts/models/<pid>/...),
        # verify that it strictly matches this project's ID.
        parts = resolved.parts
        if "models" in parts:
            try:
                m_idx = parts.index("models")
                if m_idx + 1 < len(parts):
                    folder_pid = parts[m_idx + 1]
                    # Disallow referring to another project's model directory
                    if (
                        folder_pid != str(project_id)
                        and folder_pid not in ("ELEC2_Champion_Classifier", "default")
                    ):
                        return (
                            False,
                            f"Cross-project artifact access rejected: artifact path references project '{folder_pid}', not authorized project '{project_id}'.",
                        )
            except ValueError:
                pass

        return True, ""

    def evaluate_decision(
        self,
        project_id: str,
        user: AuthUser,
        monitoring_run_id: str,
        policy_version: str = POLICY_VERSION,
        unsupervised_drift_retrain: bool = False,
        min_retrain_samples: Optional[int] = None,
    ) -> OperationalDecisionResult:
        """Deterministically evaluates operational adaptation action for a project's monitoring run."""
        # 1. Enforce Project Authorization
        verify_project_ownership(project_id, user, required_role="viewer")

        now_iso = datetime.now(timezone.utc).isoformat()

        # 2. Retrieve Authoritative Monitoring Run from Backend
        run = self.repo.get_monitoring_run(monitoring_run_id)
        if not run:
            return self._build_skip_decision(
                project_id=project_id,
                user_id=user.id,
                monitoring_run_id=monitoring_run_id,
                policy_version=policy_version,
                min_retrain_samples=min_retrain_samples,
                reason="Specified monitoring run does not exist in project history.",
                reason_codes=["ERR_MONITORING_RUN_NOT_FOUND"],
                now_iso=now_iso,
            )

        # Enforce that monitoring run belongs strictly to this project
        if str(run.get("project_id")) != str(project_id):
            return self._build_skip_decision(
                project_id=project_id,
                user_id=user.id,
                monitoring_run_id=monitoring_run_id,
                policy_version=policy_version,
                min_retrain_samples=min_retrain_samples,
                reason="Monitoring run does not belong to authorized project (project ID mismatch).",
                reason_codes=["ERR_MONITORING_RUN_PROJECT_MISMATCH"],
                now_iso=now_iso,
            )

        # Check monitoring run status
        if run.get("status") != "COMPLETED":
            return self._build_skip_decision(
                project_id=project_id,
                user_id=user.id,
                monitoring_run_id=monitoring_run_id,
                policy_version=policy_version,
                min_retrain_samples=min_retrain_samples,
                reason=f"Monitoring run is not completed (status: {run.get('status')}).",
                reason_codes=["ERR_MONITORING_RUN_INCOMPLETE"],
                now_iso=now_iso,
            )

        # 3. Retrieve Project Champion Model and Verify Physical Artifacts
        champ = self.repo.get_champion_model_version(project_id)
        if not champ:
            return self._build_skip_decision(
                project_id=project_id,
                user_id=user.id,
                monitoring_run_id=monitoring_run_id,
                policy_version=policy_version,
                min_retrain_samples=min_retrain_samples,
                reason="No active champion model registered for this project.",
                reason_codes=["ERR_NO_CHAMPION"],
                now_iso=now_iso,
            )

        model_rec, mv_rec = champ
        model_id = str(model_rec["id"])
        model_version_id = str(mv_rec["id"])
        model_type = mv_rec.get("model_type", "unknown")

        # Lineage check: Monitoring run must reference this champion model version
        run_mv_id = str(run.get("model_version_id") or "")
        if run_mv_id and run_mv_id != model_version_id:
            return self._build_skip_decision(
                project_id=project_id,
                user_id=user.id,
                monitoring_run_id=monitoring_run_id,
                model_id=model_id,
                model_version_id=model_version_id,
                policy_version=policy_version,
                min_retrain_samples=min_retrain_samples,
                reason=(
                    f"Lineage mismatch: Monitoring run evaluated model version '{run_mv_id}', "
                    f"but active champion is version '{model_version_id}'."
                ),
                reason_codes=["ERR_LINEAGE_MISMATCH"],
                now_iso=now_iso,
            )

        # Physical artifact existence check (DEF-01: Must fail closed)
        model_storage_path = mv_rec.get("storage_path") or mv_rec.get("model_artifact_path")
        valid_model, model_err = self._validate_artifact_path(model_storage_path, project_id, "model")
        if not valid_model:
            return self._build_skip_decision(
                project_id=project_id,
                user_id=user.id,
                monitoring_run_id=monitoring_run_id,
                model_id=model_id,
                model_version_id=model_version_id,
                policy_version=policy_version,
                min_retrain_samples=min_retrain_samples,
                reason=f"Champion model artifact validation failed: {model_err}",
                reason_codes=["ERR_CHAMPION_ARTIFACT_MISSING"],
                now_iso=now_iso,
            )

        prep_storage_path = mv_rec.get("preprocessor_path") or mv_rec.get("preprocessor_artifact_path")
        if prep_storage_path:
            valid_prep, prep_err = self._validate_artifact_path(prep_storage_path, project_id, "preprocessor")
            if not valid_prep:
                return self._build_skip_decision(
                    project_id=project_id,
                    user_id=user.id,
                    monitoring_run_id=monitoring_run_id,
                    model_id=model_id,
                    model_version_id=model_version_id,
                    policy_version=policy_version,
                    min_retrain_samples=min_retrain_samples,
                    reason=f"Champion preprocessor artifact validation failed: {prep_err}",
                    reason_codes=["ERR_CHAMPION_ARTIFACT_MISSING"],
                    now_iso=now_iso,
                )

        # 4. Retrieve Reference State and Verify Consistency
        ref_state = self.repo.get_reference_state(project_id, model_version_id)
        if not ref_state:
            return self._build_skip_decision(
                project_id=project_id,
                user_id=user.id,
                monitoring_run_id=monitoring_run_id,
                model_id=model_id,
                model_version_id=model_version_id,
                policy_version=policy_version,
                min_retrain_samples=min_retrain_samples,
                reason="Reference baseline state record missing for active champion.",
                reason_codes=["ERR_NO_REFERENCE_STATE"],
                now_iso=now_iso,
            )

        ref_state_id = str(ref_state["id"])
        run_ref_id = str(run.get("reference_state_id") or "")
        if run_ref_id and run_ref_id != ref_state_id:
            return self._build_skip_decision(
                project_id=project_id,
                user_id=user.id,
                monitoring_run_id=monitoring_run_id,
                model_id=model_id,
                model_version_id=model_version_id,
                reference_state_id=ref_state_id,
                policy_version=policy_version,
                min_retrain_samples=min_retrain_samples,
                reason="Reference state mismatch between monitoring run and active champion.",
                reason_codes=["ERR_LINEAGE_MISMATCH"],
                now_iso=now_iso,
            )

        # Verify reference preprocessor artifact if recorded in reference state
        ref_prep_path = ref_state.get("preprocessor_path")
        if ref_prep_path:
            valid_ref_prep, ref_prep_err = self._validate_artifact_path(ref_prep_path, project_id, "reference preprocessor")
            if not valid_ref_prep:
                return self._build_skip_decision(
                    project_id=project_id,
                    user_id=user.id,
                    monitoring_run_id=monitoring_run_id,
                    model_id=model_id,
                    model_version_id=model_version_id,
                    reference_state_id=ref_state_id,
                    policy_version=policy_version,
                    min_retrain_samples=min_retrain_samples,
                    reason=f"Reference state preprocessor validation failed: {ref_prep_err}",
                    reason_codes=["ERR_CHAMPION_ARTIFACT_MISSING"],
                    now_iso=now_iso,
                )

        # 5. Extract Evidence Metrics
        sample_count = int(run.get("sample_count", 0))
        if sample_count < 5:
            return self._build_skip_decision(
                project_id=project_id,
                user_id=user.id,
                monitoring_run_id=monitoring_run_id,
                model_id=model_id,
                model_version_id=model_version_id,
                reference_state_id=ref_state_id,
                policy_version=policy_version,
                min_retrain_samples=min_retrain_samples,
                reason=f"Monitoring batch sample count ({sample_count}) is below minimum statistical threshold of 5.",
                reason_codes=["ERR_INSUFFICIENT_SAMPLES"],
                now_iso=now_iso,
            )

        drift_summary = run.get("drift_summary") or {}
        dist_severity = float(drift_summary.get("distribution_severity", drift_summary.get("aggregate_severity", 0.0)))
        dist_category = str(drift_summary.get("distribution_severity_category", drift_summary.get("severity_category", "low")))
        max_missing_delta = float(drift_summary.get("max_missingness_delta", 0.0))
        missing_category = str(drift_summary.get("missingness_severity_category", "low"))
        overall_severity_category = str(drift_summary.get("severity_category", "low"))

        labels_available = bool(run.get("labels_available", False))
        perf_metrics = run.get("performance_metrics") or {}
        degradation_dict = perf_metrics.get("degradation") or {}
        champion_degradation = (
            float(degradation_dict["macro_f1"]) if labels_available and "macro_f1" in degradation_dict else None
        )
        calc_config = run.get("calculation_config") or {}
        boot = perf_metrics.get("degradation_bootstrap") or {}
        degradation_quantiles = tuple(boot["quantiles"]) if labels_available and boot.get("quantiles") else None

        # 6. Assemble the decision state z_t from persisted evidence (protocol v1.1)
        ref_meta = ref_state.get("metadata") or {}
        champ_classes = [str(c) for c in (ref_meta.get("target_classes") or [])]
        champ_features = list((ref_state.get("feature_schema") or {}).get("features", []))
        batch_df, batch_reason = monitoring_service.load_batch_dataframe(calc_config.get("batch_source"))
        labelled_count, labelled_classes = self._labelled_counts(
            batch_df, ref_state.get("target_column"), champ_classes, perf_metrics, labels_available
        )
        historical = (
            self._historical_candidates(
                project_id, model_version_id, champ_features, champ_classes, batch_df,
                ref_state.get("target_column"), perf_metrics, calc_config, mv_rec, ref_state,
            )
            if labels_available and batch_df is not None
            else []
        )
        # U16: what earlier adaptations of this project really gained scales the benefit each action may claim
        recovery_fractions, action_outcomes = recovery_evidence(self.repo, project_id, run, self.policy_config)
        state = DecisionState(
            drift_score=dist_severity,
            severity_category=dist_category,
            sample_count=sample_count,
            max_missingness_delta=max_missing_delta,
            labels_available=labels_available,
            labelled_count=labelled_count,
            labelled_class_count=labelled_classes,
            champion_degradation=champion_degradation,
            champion_model_type=str(model_type),
            historical_candidates=tuple(historical),
            min_retrain_samples=min_retrain_samples,
            degradation_quantiles=degradation_quantiles,
            recovery_fractions=recovery_fractions,
        )

        # Deterministic fingerprint over every input the policy uses (idempotency, DEF-03)
        hist_fp = ";".join(
            f"{h.model_version_id}:{h.regime_distance}:{h.measured_macro_f1}:{h.schema_compatible}:{h.artifacts_loadable}:"
            f"{h.gain_quantiles[5] if h.gain_quantiles else None}"
            for h in historical
        )
        hist_fp += f"|degq:{degradation_quantiles[5] if degradation_quantiles else None}|rho:{recovery_fractions}"
        fp_components = (
            f"{project_id}:{monitoring_run_id}:{model_version_id}:{ref_state_id}:{dist_severity:.4f}:{dist_category}:"
            f"{max_missing_delta:.4f}:{labels_available}:{champion_degradation}:{labelled_count}:{labelled_classes}:"
            f"{hist_fp}:{min_retrain_samples}:{policy_version}:{POLICY_VERSION}"
        )
        evidence_fingerprint = hashlib.sha256(fp_components.encode("utf-8")).hexdigest()

        existing_decision = self.repo.get_policy_decision_by_fingerprint(project_id, evidence_fingerprint)
        if existing_decision:
            logger.info("Returning existing idempotent decision for fingerprint '%s'", evidence_fingerprint)
            return self._record_to_result(existing_decision)

        # 7. Single authoritative policy (src/amda/policy/amda_policy.py)
        outcome = decide(state, self.policy_config)
        selected_action = outcome.selected_action
        reason_codes = outcome.reason_codes
        decision_reason = outcome.decision_reason
        feasible_actions = outcome.feasible_actions
        rejected_reasons = outcome.rejected_reasons

        # 8. Construct Evidence Snapshot and Persist
        evidence_snapshot = {
            "monitoring_run_id": monitoring_run_id,
            "project_id": project_id,
            "model_id": model_id,
            "model_version_id": model_version_id,
            "reference_state_id": ref_state_id,
            "model_type": model_type,
            "sample_count": sample_count,
            "distribution_severity": dist_severity,
            "distribution_severity_category": dist_category,
            "severity_thresholds": drift_summary.get("thresholds_used"),
            "max_missingness_delta": max_missing_delta,
            "missingness_severity_category": missing_category,
            "overall_severity_category": overall_severity_category,
            "labels_available": labels_available,
            "macro_f1_degradation": champion_degradation,
            "max_performance_degradation": champion_degradation or 0.0,
            "labelled_count": labelled_count,
            "labelled_class_count": labelled_classes,
            "batch_source_status": batch_reason,
            "decision_state": state.to_dict(),
            "evidence_label": outcome.evidence_label,
            "utility_scores": outcome.utility_scores,
            "rejected_reasons": rejected_reasons,
            "reason_codes": reason_codes,
            "not_modelled": outcome.not_modelled,
            "confidence": outcome.confidence,
            "confidence_by_action": outcome.confidence_by_action,
            "benefit_lower_bounds": outcome.benefit_lower_bounds,
            "recovery_fractions": dict(recovery_fractions),
            "action_outcomes": action_outcomes,
            "confidence_level": self.policy_config.confidence_level,
            "reuse_target_model_version_id": outcome.selected_model_version_id,
            "policy_engine_version": outcome.policy_version,
            "unsupervised_drift_retrain_requested": unsupervised_drift_retrain,
            "min_retrain_samples": min_retrain_samples if min_retrain_samples is not None else self.policy_config.min_sample_size,
            "evidence_fingerprint": evidence_fingerprint,
            "execution_status": "NOT_EXECUTED",
        }

        decision_id = str(uuid.uuid4())
        persisted = self.repo.store_policy_decision(
            window_id=run.get("current_window_id"),
            policy_variant=policy_version,
            selected_action=selected_action,
            decision_reason=decision_reason,
            utility_scores=outcome.utility_scores,
            feasible_actions=feasible_actions,
            evidence_snapshot=evidence_snapshot,
            project_id=project_id,
            user_id=user.id,
            monitoring_run_id=monitoring_run_id,
            model_id=model_id,
            model_version_id=model_version_id,
            reference_state_id=ref_state_id,
            reason_codes=reason_codes,
            execution_status="NOT_EXECUTED",
            evidence_fingerprint=evidence_fingerprint,
            decision_id=decision_id,
        )

        logger.info(
            "Recorded operational decision '%s' (%s) for project '%s' and run '%s'",
            selected_action,
            reason_codes,
            project_id,
            monitoring_run_id,
        )

        return OperationalDecisionResult(
            id=decision_id,
            project_id=project_id,
            monitoring_run_id=monitoring_run_id,
            model_id=model_id,
            model_version_id=model_version_id,
            reference_state_id=ref_state_id,
            selected_action=selected_action,
            decision_reason=decision_reason,
            reason_codes=reason_codes,
            feasible_actions=feasible_actions,
            rejected_reasons=rejected_reasons,
            evidence_snapshot=evidence_snapshot,
            policy_version=policy_version,
            evidence_fingerprint=evidence_fingerprint,
            execution_status="NOT_EXECUTED",
            created_at=now_iso,
        )

    # ------------------------------------------------------------------
    # Evidence helpers (protocol v1.1)
    # ------------------------------------------------------------------

    @staticmethod
    def _labelled_counts(
        batch_df: Optional[pd.DataFrame],
        target_column: Optional[str],
        classes: List[str],
        perf_metrics: Dict[str, Any],
        labels_available: bool,
    ) -> Tuple[int, int]:
        """(labelled rows, distinct labelled classes) usable for training, from the batch itself when available."""
        if not labels_available:
            return 0, 0
        if batch_df is not None and target_column and target_column in batch_df.columns and classes:
            encoded, _ = _encode_labels(batch_df[target_column], classes, model=None)
            if encoded is not None:
                valid = encoded[~np.isnan(encoded)]
                return int(len(valid)), int(len(np.unique(valid)))
        status = perf_metrics.get("status")
        n = int(perf_metrics.get("evaluated_samples") or 0)
        return n, (1 if status == "EVALUATED_SINGLE_CLASS" else (2 if n else 0))

    def _historical_candidates(
        self,
        project_id: str,
        champion_version_id: str,
        champ_features: List[str],
        champ_classes: List[str],
        batch_df: pd.DataFrame,
        target_column: Optional[str],
        perf_metrics: Dict[str, Any],
        calc_config: Dict[str, Any],
        champ_ver: Dict[str, Any],
        champ_ref: Dict[str, Any],
    ) -> List[HistoricalCandidate]:
        """Former champions with recorded references, measured on the current labelled batch (H_t, M_t)."""
        champ_f1 = (perf_metrics.get("current_metrics") or {}).get("macro_f1")
        baseline_f1 = (perf_metrics.get("baseline_metrics") or {}).get("macro_f1")
        if champ_f1 is None or not baseline_f1 or not target_column or target_column not in batch_df.columns:
            return []
        weights = (
            float(calc_config.get("alpha_ks", 0.40)),
            float(calc_config.get("beta_w1", 0.30)),
            float(calc_config.get("gamma_js", 0.30)),
        )
        # Champion predictions on the labelled batch rows, for paired bootstrap of each historical gain (U3)
        champ_preds, champ_mask, champ_y = None, None, None
        try:
            champ_model = safe_load_artifact(champ_ver.get("storage_path"))
            champ_prep = safe_load_artifact(champ_ver.get("preprocessor_path") or champ_ref.get("preprocessor_path"))
            enc, _ = _encode_labels(batch_df[target_column], champ_classes, champ_model)
            if enc is not None:
                champ_mask = ~np.isnan(enc)
                champ_y = enc[champ_mask].astype(int)
                champ_preds = champ_model.predict(champ_prep.transform(batch_df.loc[champ_mask, champ_features]))
        except Exception as exc:
            logger.info("Champion predictions unavailable for paired REUSE evidence: %s", exc)

        candidates: List[HistoricalCandidate] = []
        archived = [
            v for v in self.repo.select("model_versions", filters={"project_id": str(project_id), "status": "archived"})
            if str(v.get("id")) != str(champion_version_id)
        ]
        for mv in archived:
            ref_k = self.repo.get_reference_state(project_id, model_version_id=str(mv["id"]))
            if not ref_k:
                continue  # never a champion with a recorded reference: not a historical regime
            meta_k = ref_k.get("metadata") or {}
            classes_k = [str(c) for c in (meta_k.get("target_classes") or [])]
            features_k = list((ref_k.get("feature_schema") or {}).get("features", []))
            compatible = features_k == champ_features and bool(classes_k) and classes_k == champ_classes

            loadable, model_k, prep_k = False, None, None
            try:
                model_k = safe_load_artifact(mv.get("storage_path"))
                prep_k = safe_load_artifact(mv.get("preprocessor_path") or ref_k.get("preprocessor_path"))
                loadable = hasattr(model_k, "predict") and hasattr(prep_k, "transform")
            except Exception as exc:
                logger.info("Historical model %s not loadable: %s", mv.get("id"), exc)

            distance, threshold = None, None
            ref_df_k, _ = monitoring_service._resolve_reference_dataframe(ref_k, project_id)
            if ref_df_k is not None and compatible:
                distance = monitoring_service.compute_distribution_distance(ref_df_k, batch_df, features_k, weights)
                threshold = float(calibrated_severity_thresholds(len(ref_df_k), len(batch_df), weights=weights)["theta_1"])

            measured_f1, gain_quantiles = None, None
            if loadable and compatible and champ_preds is not None and int(champ_mask.sum()) >= 5:
                # Same rows as the champion (identical class encoding is part of compatibility)
                preds = model_k.predict(prep_k.transform(batch_df.loc[champ_mask, features_k]))
                measured_f1 = float(f1_score(champ_y, preds, average="macro", zero_division=0))
                gain_quantiles = tuple(
                    bootstrap_gain(champ_y, preds, champ_preds)["quantiles"]
                )

            abs_gain = None if measured_f1 is None else round(measured_f1 - float(champ_f1), 6)
            candidates.append(HistoricalCandidate(
                model_version_id=str(mv["id"]),
                regime_distance=None if distance is None else round(distance, 6),
                regime_threshold=threshold,
                schema_compatible=compatible,
                artifacts_loadable=loadable,
                measured_macro_f1=None if measured_f1 is None else round(measured_f1, 6),
                absolute_gain=abs_gain,
                created_at=str(mv.get("created_at") or ""),
                gain_quantiles=gain_quantiles,
            ))
        return candidates

    def list_project_decisions(self, project_id: str, user: AuthUser) -> List[Dict[str, Any]]:
        """Retrieves historical operational decisions scoped strictly to authorized project."""
        verify_project_ownership(project_id, user, required_role="viewer")
        return self.repo.get_policy_decisions(project_id)

    def get_decision_details(self, decision_id: str, user: AuthUser) -> Dict[str, Any]:
        """Retrieves single operational decision details with tenant ownership check."""
        rec = self.repo.get_by_id("policy_decisions", decision_id)
        if not rec:
            raise HTTPException(status_code=404, detail=f"Decision '{decision_id}' not found.")
        pid = rec.get("project_id")
        if pid:
            verify_project_ownership(pid, user, required_role="viewer")
        elif rec.get("user_id") and str(rec["user_id"]) != str(user.id):
            raise HTTPException(status_code=403, detail="Access denied: unauthorized decision access.")
        return rec

    def _build_skip_decision(
        self,
        project_id: str,
        user_id: str,
        monitoring_run_id: str,
        policy_version: str,
        reason: str,
        reason_codes: List[str],
        now_iso: str,
        model_id: Optional[str] = None,
        model_version_id: Optional[str] = None,
        reference_state_id: Optional[str] = None,
        min_retrain_samples: Optional[int] = None,
    ) -> OperationalDecisionResult:
        """Helper to safely construct and persist a fail-closed SKIP decision (DEF-02, DEF-03).
        
        Guarantees strict idempotency by evaluating canonical fingerprint prior to persistence.
        """
        # Canonical SKIP fingerprint: project_id, monitoring_run_id, model/ref lineage, sorted reason codes, policy
        fp_components = (
            f"{project_id}:{monitoring_run_id}:{model_version_id or 'none'}:{reference_state_id or 'none'}:"
            f"{':'.join(sorted(reason_codes))}:{min_retrain_samples}:{policy_version}"
        )
        fp = hashlib.sha256(fp_components.encode("utf-8")).hexdigest()

        # Idempotency check: Return existing decision if this exact SKIP scenario was already evaluated
        existing_decision = self.repo.get_policy_decision_by_fingerprint(project_id, fp)
        if existing_decision:
            logger.info("Returning existing idempotent SKIP decision for fingerprint '%s'", fp)
            return self._record_to_result(existing_decision)

        decision_id = str(uuid.uuid4())
        evidence_snapshot = {
            "monitoring_run_id": monitoring_run_id,
            "project_id": project_id,
            "model_id": model_id,
            "model_version_id": model_version_id,
            "reference_state_id": reference_state_id,
            "reason": reason,
            "reason_codes": reason_codes,
            "min_retrain_samples": min_retrain_samples,
            "evidence_fingerprint": fp,
            "execution_status": "NOT_EXECUTED",
        }

        # Store in persistence for full auditability
        try:
            persisted = self.repo.store_policy_decision(
                window_id=None,
                policy_variant=policy_version,
                selected_action="SKIP",
                decision_reason=reason,
                utility_scores={},
                feasible_actions=["SKIP"],
                evidence_snapshot=evidence_snapshot,
                project_id=project_id,
                user_id=user_id,
                monitoring_run_id=monitoring_run_id,
                model_id=model_id,
                model_version_id=model_version_id,
                reference_state_id=reference_state_id,
                reason_codes=reason_codes,
                execution_status="NOT_EXECUTED",
                evidence_fingerprint=fp,
                decision_id=decision_id,
            )
            # If repo store returned an existing record due to concurrency race, return that
            if persisted and persisted.get("id") != decision_id:
                return self._record_to_result(persisted)
        except Exception as exc:
            # Handle concurrent uniqueness collision safely by retrieving existing
            existing_decision = self.repo.get_policy_decision_by_fingerprint(project_id, fp)
            if existing_decision:
                return self._record_to_result(existing_decision)
            raise exc

        return OperationalDecisionResult(
            id=decision_id,
            project_id=project_id,
            monitoring_run_id=monitoring_run_id,
            model_id=model_id,
            model_version_id=model_version_id,
            reference_state_id=reference_state_id,
            selected_action="SKIP",
            decision_reason=reason,
            reason_codes=reason_codes,
            feasible_actions=["SKIP"],
            rejected_reasons={
                "RETRAIN": "Ineligible due to missing/inconsistent evidence.",
                "UPDATE": "Ineligible due to missing/inconsistent evidence.",
                "REUSE": "Ineligible due to missing/inconsistent evidence.",
            },
            evidence_snapshot=evidence_snapshot,
            policy_version=policy_version,
            evidence_fingerprint=fp,
            execution_status="NOT_EXECUTED",
            created_at=now_iso,
        )

    def _record_to_result(self, rec: Dict[str, Any]) -> OperationalDecisionResult:
        snap = rec.get("evidence_snapshot") or {}
        return OperationalDecisionResult(
            id=str(rec.get("id")),
            project_id=str(rec.get("project_id")),
            monitoring_run_id=str(rec.get("monitoring_run_id") or snap.get("monitoring_run_id", "")),
            model_id=rec.get("model_id") or snap.get("model_id"),
            model_version_id=rec.get("model_version_id") or snap.get("model_version_id"),
            reference_state_id=rec.get("reference_state_id") or snap.get("reference_state_id"),
            selected_action=rec.get("selected_action", "SKIP"),
            decision_reason=rec.get("decision_reason", ""),
            reason_codes=rec.get("reason_codes") or snap.get("reason_codes", []),
            feasible_actions=rec.get("feasible_actions") or [],
            rejected_reasons=snap.get("rejected_reasons") or {},
            evidence_snapshot=snap,
            policy_version=rec.get("policy_variant", "v1.0"),
            evidence_fingerprint=rec.get("evidence_fingerprint") or snap.get("evidence_fingerprint", ""),
            execution_status=rec.get("execution_status", "NOT_EXECUTED"),
            created_at=str(rec.get("created_at", "")),
        )


adaptation_decision_service = AdaptationDecisionService()
