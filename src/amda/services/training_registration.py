"""Registration of operator-initiated training results (decision U10, 2026-10-29).

When a project already has a champion, a newly trained model is only a CANDIDATE. It is evaluated
head-to-head against the champion on the candidate's own holdout with the frozen multi_metric_v1 gate.
The operator's training request is recorded as an explicit RETRAIN decision and execution, so the
existing approved, atomic promotion endpoint can promote the candidate. Nothing here changes the champion.
"""

from __future__ import annotations
import hashlib
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from ..models.artifacts import safe_load_artifact
from ..persistence.repository import AMDARepository
from .candidate_evaluation_policy import MultiMetricEvaluationPolicy, MultiMetricPolicyConfig

logger = logging.getLogger("amda.services.training_registration")


def project_evaluation_policy_config(repo: AMDARepository, project_id: str) -> MultiMetricPolicyConfig:
    """multi_metric_v1 with the project's optional overrides (an override changes the hash, so promotion fails closed)."""
    project = repo.get_by_id("projects", str(project_id)) or {}
    cfg = (project.get("settings") or {}).get("evaluation_policy_config") or {}
    return MultiMetricPolicyConfig(
        policy_version="multi_metric_v1",
        margin_threshold=float(cfg.get("margin_threshold", 0.0100)),
        accuracy_epsilon=float(cfg.get("accuracy_epsilon", 0.0100)),
        recall_epsilon=float(cfg.get("recall_epsilon", 0.0300)),
        precision_epsilon=float(cfg.get("precision_epsilon", 0.0300)),
        bootstrap_b=int(cfg.get("bootstrap_b", 1000)),
        confidence_level=float(cfg.get("confidence_level", 0.95)),
        seed=int(cfg.get("seed", 42)),
        min_holdout_samples=int(cfg.get("min_holdout_samples", 20)),
        min_class_support=int(cfg.get("min_class_support", 5)),
    )


def evaluate_manual_candidate(
    repo: AMDARepository,
    project_id: str,
    user_id: Optional[str],
    candidate_model_version_id: str,
    candidate_model: Any,
    candidate_preprocessor: Any,
    X_test_raw: pd.DataFrame,
    y_test: np.ndarray,
    target_classes: List[str],
    feature_names: List[str],
    training_data_sha256: str = "",
) -> Dict[str, Any]:
    """Validates a manually trained candidate against the current champion and binds it for promotion."""
    champ = repo.get_champion_model_version(project_id)
    if not champ:
        return {"status": "CANDIDATE_NO_CHAMPION", "passed": False,
                "rejection_reasons": ["Project has no champion to compare against."]}
    champ_model_rec, champ_ver = champ
    champ_id = str(champ_ver["id"])
    champ_ref = repo.get_reference_state(project_id, model_version_id=champ_id) or {}
    champ_features = list((champ_ref.get("feature_schema") or {}).get("features", []))
    champ_classes = [str(c) for c in ((champ_ref.get("metadata") or {}).get("target_classes") or [])]

    if champ_features != list(feature_names) or not champ_classes or champ_classes != [str(c) for c in target_classes]:
        reason = (
            "CANDIDATE_INCOMPATIBLE: feature schema or class encoding differs from the champion "
            f"(champion features={champ_features[:10]}, classes={champ_classes}; candidate features="
            f"{list(feature_names)[:10]}, classes={list(target_classes)}). Head-to-head evaluation is invalid; "
            "train in a new project for a different task."
        )
        repo.update("model_versions", candidate_model_version_id, {"status": "rejected"})
        return {"status": "CANDIDATE_INCOMPATIBLE", "passed": False, "rejection_reasons": [reason],
                "candidate_model_version_id": candidate_model_version_id}

    champ_model = safe_load_artifact(champ_ver.get("storage_path"))
    champ_prep = safe_load_artifact(champ_ver.get("preprocessor_path") or champ_ref.get("preprocessor_path"))
    champ_preds = champ_model.predict(champ_prep.transform(X_test_raw[feature_names]))
    cand_preds = candidate_model.predict(candidate_preprocessor.transform(X_test_raw[feature_names]))

    policy_config = project_evaluation_policy_config(repo, project_id)
    eval_res = MultiMetricEvaluationPolicy(config=policy_config).evaluate(
        y_true=np.asarray(y_test).astype(int), y_pred_candidate=cand_preds, y_pred_incumbent=champ_preds,
    )

    fingerprint = hashlib.sha256(
        f"manual_training:{project_id}:{candidate_model_version_id}:{champ_id}:{training_data_sha256}".encode("utf-8")
    ).hexdigest()
    now_iso = datetime.now(timezone.utc).isoformat()
    metrics = {
        "action": "RETRAIN",
        "source": "manual_training",
        "candidate_trained": True,
        "candidate_model_version_id": candidate_model_version_id,
        "gain": eval_res.primary_metric_gain,
        "passed_validation": eval_res.passed,
        "rejection_reasons": eval_res.rejection_reasons,
        "evaluation_mode": "HEAD_TO_HEAD_HOLDOUT",
        "champion_promoted": False,
    }

    decision = repo.store_policy_decision(
        window_id=None,
        policy_variant="MANUAL",
        selected_action="RETRAIN",
        decision_reason="Operator-initiated training in a project with an active champion; registered as a candidate.",
        utility_scores={},
        feasible_actions=["RETRAIN"],
        evidence_snapshot={
            "source": "manual_training",
            "candidate_model_version_id": candidate_model_version_id,
            "training_data_sha256": training_data_sha256,
            "evidence_fingerprint": fingerprint,
            "execution_status": "SUCCEEDED",
        },
        project_id=project_id,
        user_id=user_id,
        model_id=str(champ_model_rec["id"]),
        model_version_id=champ_id,
        reason_codes=["MANUAL_TRAINING_CANDIDATE"],
        execution_status="SUCCEEDED",
        evidence_fingerprint=fingerprint,
    )
    execution = repo.create_adaptation_execution(
        project_id=project_id,
        decision_id=str(decision["id"]),
        action_type="RETRAIN",
        status="SUCCEEDED",
        idempotency_key=f"manual_training_{candidate_model_version_id}",
        evidence_fingerprint=fingerprint,
        source_champion_version_id=champ_id,
        approved_by=user_id,
        approved_at=now_iso,
        execution_metrics=metrics,
    )
    execution_id = str(execution["id"])
    repo.update_adaptation_execution(execution_id, {"candidate_model_version_id": candidate_model_version_id})
    repo.store_candidate_validation(
        execution_id=execution_id,
        candidate_model_version_id=candidate_model_version_id,
        baseline_model_version_id=champ_id,
        candidate_score=eval_res.candidate_metrics.get("macro_f1"),
        incumbent_score=eval_res.baseline_metrics.get("macro_f1"),
        gain=eval_res.primary_metric_gain,
        passed=eval_res.passed,
        margin_threshold=policy_config.margin_threshold,
        rejection_reasons=eval_res.rejection_reasons,
        candidate_metrics=eval_res.candidate_metrics,
        baseline_metrics={**eval_res.baseline_metrics, "evaluation_mode": "HEAD_TO_HEAD_HOLDOUT"},
    )
    repo.store_adaptation_audit_event(
        execution_id=execution_id,
        project_id=project_id,
        event_type="CANDIDATE_VALIDATION_PASSED" if eval_res.passed else "CANDIDATE_VALIDATION_FAILED",
        performed_by=user_id,
        payload={**metrics, "terminal_outcome": eval_res.terminal_outcome},
    )
    if not eval_res.passed:
        repo.update("model_versions", candidate_model_version_id, {"status": "rejected"})

    return {
        "status": "CANDIDATE_VALIDATED" if eval_res.passed else "CANDIDATE_REJECTED",
        "passed": eval_res.passed,
        "gain": eval_res.primary_metric_gain,
        "rejection_reasons": eval_res.rejection_reasons,
        "terminal_outcome": eval_res.terminal_outcome,
        "execution_id": execution_id,
        "candidate_model_version_id": candidate_model_version_id,
        "source_champion_version_id": champ_id,
        "evidence_fingerprint": fingerprint,
        "project_id": project_id,
    }
