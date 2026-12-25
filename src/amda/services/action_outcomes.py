"""What past adaptations actually gained (protocol_v1_1.yaml, U16), for the platform's decision service.

For every executed RETRAIN / UPDATE / REUSE, the next labelled monitoring batch scores the candidate against the
champion whose loss triggered it. The result is stored once on the execution record (execution_metrics
.next_batch_outcome), whether or not the candidate was promoted, and feeds policy/action_benefit.RecoveryHistory.
"""

from __future__ import annotations
import logging
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

from ..models.artifacts import safe_load_artifact
from ..persistence.repository import AMDARepository
from ..policy.action_benefit import ADAPTATIONS, RecoveryHistory
from ..policy.amda_policy import PolicyConfig, lower_bound
from .monitoring_service import _encode_labels, monitoring_service

logger = logging.getLogger("amda.services.action_outcomes")
OUTCOME_KEY = "next_batch_outcome"
MIN_ROWS = 20    # same adequacy as the promotion gate


def _batch_identity(run: Dict[str, Any]) -> Optional[str]:
    source = (run.get("calculation_config") or {}).get("batch_source") or {}
    key = source.get("sha256") or source.get("sample_id") or source.get("path")
    return str(key) if key else None


def _predicted_benefit(decision: Dict[str, Any], action: str, level: float) -> Optional[float]:
    """The unscaled lower bound the decision used for this action, from its stored evidence."""
    snapshot = decision.get("evidence_snapshot") or {}
    state = snapshot.get("decision_state") or {}
    quantiles = state.get("degradation_quantiles")
    if action == "REUSE":
        target = str(snapshot.get("reuse_target_model_version_id"))
        quantiles = next((h.get("gain_quantiles") for h in state.get("historical_candidates") or []
                          if str(h.get("model_version_id")) == target), None)
    return lower_bound(tuple(quantiles), level) if quantiles else None


def _macro_f1(repo: AMDARepository, project_id: str, version_id: str, batch: pd.DataFrame,
              rows: np.ndarray, y: np.ndarray, features: List[str]) -> float:
    version = repo.get_by_id("model_versions", version_id) or {}
    ref = repo.get_reference_state(project_id, model_version_id=version_id) or {}
    model = safe_load_artifact(version.get("storage_path"))
    prep = safe_load_artifact(version.get("preprocessor_path") or ref.get("preprocessor_path"))
    return float(f1_score(y, model.predict(prep.transform(batch.loc[rows, features])), average="macro", zero_division=0))


def _score(repo: AMDARepository, project_id: str, candidate_id: str, champion_id: str, run: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    batch, reason = monitoring_service.load_batch_dataframe((run.get("calculation_config") or {}).get("batch_source"))
    refs = [repo.get_reference_state(project_id, model_version_id=v) or {} for v in (champion_id, candidate_id)]
    schema = [(list((r.get("feature_schema") or {}).get("features", [])),
               [str(c) for c in ((r.get("metadata") or {}).get("target_classes") or [])]) for r in refs]
    features, classes = schema[0]
    target = refs[0].get("target_column")
    if batch is None or not features or not classes or schema[0] != schema[1] or target not in batch.columns:
        logger.info("Outcome of candidate %s cannot be scored: %s", candidate_id, reason if batch is None else "schema mismatch")
        return None
    encoded, _ = _encode_labels(batch[target], classes, model=None)
    if encoded is None:
        return None
    rows = ~np.isnan(encoded)
    y = encoded[rows].astype(int)
    if len(y) < MIN_ROWS or len(np.unique(y)) < 2:
        return None
    cand, champ = (_macro_f1(repo, project_id, v, batch, rows, y, features) for v in (candidate_id, champion_id))
    return {"realised_gain": round(cand - champ, 6), "candidate_macro_f1": round(cand, 6),
            "champion_macro_f1": round(champ, 6), "evaluated_samples": int(len(y))}


def recovery_evidence(repo: AMDARepository, project_id: str, current_run: Dict[str, Any], cfg: PolicyConfig,
                      ) -> Tuple[Tuple[Tuple[str, float], ...], List[Dict[str, Any]]]:
    """(recovery fraction per action, outcomes used) for a decision on current_run.

    Only labelled batches up to and including current_run count. The scoring batch must differ from the triggering
    batch, because the candidate was trained on that one. Outcomes that cannot be scored are left out, never guessed.
    """
    history = RecoveryHistory(cfg.benefit_prior_strength, cfg.benefit_decay, cfg.tau_perf_severe)
    runs = sorted((r for r in repo.get_monitoring_runs(project_id)
                   if r.get("status") == "COMPLETED" and r.get("labels_available")),
                  key=lambda r: (str(r.get("created_at") or ""), str(r["id"])))
    position = {str(r["id"]): i for i, r in enumerate(runs)}
    now = position.get(str(current_run["id"]))
    if now is None:                       # unlabelled batch: no benefit can be claimed anyway
        return history.fractions(0), []
    used: List[Dict[str, Any]] = []
    for ex in repo.list_adaptation_executions(project_id):
        action, candidate = ex.get("action_type"), ex.get("candidate_model_version_id")
        if ex.get("status") != "SUCCEEDED" or action not in ADAPTATIONS or not candidate:
            continue
        metrics = dict(ex.get("execution_metrics") or {})
        outcome = metrics.get(OUTCOME_KEY)
        if not outcome:
            decision = repo.get_by_id("policy_decisions", str(ex.get("decision_id"))) or {}
            start = position.get(str(decision.get("monitoring_run_id")))
            predicted = _predicted_benefit(decision, action, cfg.confidence_level)
            champion = decision.get("model_version_id")
            if start is None or predicted is None or not champion:
                continue                  # e.g. operator-initiated training: no benefit was predicted
            trigger = _batch_identity(runs[start])
            later = next((r for r in runs[start + 1: now + 1] if _batch_identity(r) not in (None, trigger)), None)
            if later is None:
                continue
            try:
                scored = _score(repo, project_id, str(candidate), str(champion), later)
            except Exception as exc:
                logger.warning("Outcome of execution %s could not be scored: %s", ex.get("id"), exc)
                continue
            if scored is None:
                continue
            outcome = {"monitoring_run_id": str(later["id"]), "predicted_benefit": round(predicted, 6), **scored}
            metrics[OUTCOME_KEY] = outcome
            repo.update_adaptation_execution(str(ex["id"]), {"execution_metrics": metrics})
        observed = position.get(str(outcome["monitoring_run_id"]))
        if observed is None or observed > now:
            continue
        history.record(action, observed, outcome["predicted_benefit"], outcome["realised_gain"])
        used.append({"execution_id": str(ex["id"]), "action": action, "batches_ago": now - observed, **outcome})
    return history.fractions(now), used
