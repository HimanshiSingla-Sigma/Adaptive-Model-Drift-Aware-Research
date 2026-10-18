"""LangGraph Node Implementations for AMDA Agentic Workflow."""

from __future__ import annotations
import time
from typing import Dict, Any, List, Optional
import numpy as np

from .state import AgentState
from ..monitoring.drift_metrics import calculate_feature_drift
from ..monitoring.severity import calculate_drift_severity
from ..monitoring.performance_metrics import calculate_window_performance
from ..policy.models import EvidenceObject, AdaptationAction
from ..policy.engine import AMDAEngine
from ..policy.candidate_validation import validate_candidate_model
from ..policy.compatibility import is_model_update_compatible
from ..models.training import train_baseline_models
from ..models.evaluation import evaluate_classification
from ..xai.summary import generate_xai_package
from ..agents.explainer import explain_adaptation_evidence


def validate_data_node(state: AgentState) -> Dict[str, Any]:
    """Node 1: Validates ingested monitoring data quality and sample sufficiency."""
    cur_data = state.get("current_data")
    trace = list(state.get("audit_trace", []))

    if cur_data is None or len(cur_data) == 0:
        msg = "Data quality failure: current data window is empty"
        trace.append({"step": "validate_data", "status": "FAILED", "detail": msg})
        return {
            "data_quality_valid": False,
            "data_quality_report": {"valid": False, "reason": msg},
            "sample_count": 0,
            "audit_trace": trace,
        }

    has_nan = bool(np.isnan(cur_data).any())
    has_inf = bool(np.isinf(cur_data).any())
    sample_count = len(cur_data)
    is_valid = not (has_nan or has_inf) and sample_count >= 10

    report = {
        "valid": is_valid,
        "sample_count": sample_count,
        "has_nan": has_nan,
        "has_inf": has_inf,
    }
    trace.append({"step": "validate_data", "status": "PASSED" if is_valid else "FAILED", "detail": report})

    return {
        "data_quality_valid": is_valid,
        "data_quality_report": report,
        "sample_count": sample_count,
        "audit_trace": trace,
    }


def calculate_drift_node(state: AgentState) -> Dict[str, Any]:
    """Node 2: Computes multi-metric drift (KS, Wasserstein-1, JS, PSI) and aggregate severity."""
    trace = list(state.get("audit_trace", []))
    ref_data = state["reference_data"]
    cur_data = state["current_data"]
    feat_names = state.get("feature_names", [f"feat_{i}" for i in range(cur_data.shape[1])])

    scores = []
    for i in range(cur_data.shape[1]):
        score = calculate_feature_drift(
            ref_data[:, i],
            cur_data[:, i],
            feature_name=feat_names[i],
            alpha_ks=0.05,
            psi_threshold=0.10,
        )
        scores.append(score)

    severity = calculate_drift_severity(scores, alpha_ks=0.40, beta_w1=0.30, gamma_js=0.30)
    trace.append({
        "step": "calculate_drift",
        "status": "COMPLETED",
        "detail": {
            "aggregate_severity": severity.aggregate_severity,
            "severity_category": severity.severity_category,
            "top_feature": severity.top_drifting_features[0] if severity.top_drifting_features else None,
        },
    })

    return {
        "drift_metrics": {s.feature_name: s.to_dict() for s in scores},
        "aggregate_severity": severity.aggregate_severity,
        "severity_category": severity.severity_category,
        "top_drifting_features": severity.top_drifting_features,
        "audit_trace": trace,
    }


def evaluate_performance_node(state: AgentState) -> Dict[str, Any]:
    """Node 3: Evaluates predictive performance on current window with strict label independence."""
    trace = list(state.get("audit_trace", []))
    y_true = state.get("current_labels")
    cur_data = state["current_data"]
    model = state["incumbent_model"]
    baseline_metrics = state.get("baseline_metrics", {})

    y_pred = model.predict(cur_data)
    y_proba = model.predict_proba(cur_data) if hasattr(model, "predict_proba") else None

    perf_evidence = calculate_window_performance(
        y_true=y_true,
        y_pred=y_pred,
        y_proba=y_proba,
        baseline_metrics=baseline_metrics,
        primary_metric="macro_f1",
    )

    trace.append({
        "step": "evaluate_performance",
        "status": "COMPLETED",
        "labels_available": perf_evidence.labels_available,
        "degradation": perf_evidence.primary_degradation if perf_evidence.labels_available else "UNAVAILABLE",
    })

    return {
        "labels_available": perf_evidence.labels_available,
        "performance_metrics": perf_evidence.current_metrics,
        "performance_degradation": perf_evidence.primary_degradation,
        "audit_trace": trace,
    }


def evaluate_policy_node(state: AgentState) -> Dict[str, Any]:
    """Node 4: Evaluates authoritative deterministic AMDA policy (Algorithm 1)."""
    trace = list(state.get("audit_trace", []))
    engine = AMDAEngine()

    incumbent = state["incumbent_model"]
    evidence = EvidenceObject(
        data_quality_valid=state["data_quality_valid"],
        sample_count=state["sample_count"],
        drift_severity=state.get("aggregate_severity", 0.0),
        severity_category=state.get("severity_category", "low"),
        top_drifting_features=state.get("top_drifting_features", []),
        labels_available=state.get("labels_available", False),
        performance_degradation=state.get("performance_degradation", 0.0),
        current_performance=state.get("performance_metrics"),
        baseline_performance=state.get("baseline_metrics"),
        model_type=incumbent.__class__.__name__,
        supports_incremental_update=is_model_update_compatible(incumbent),
        has_compatible_historical_concept=False,
        budget_allows_retraining=True,
    )

    variant = state.get("policy_variant", "A0")
    decision = engine.evaluate(evidence, policy_variant=variant)

    trace.append({
        "step": "evaluate_policy",
        "action": str(decision.selected_action),
        "reason": decision.decision_reason,
        "variant": variant,
    })

    return {
        "decision": decision.to_dict(),
        "selected_action": str(decision.selected_action),
        "feasible_actions": decision.feasible_actions,
        "rejected_reasons": decision.rejected_reasons,
        "utility_scores": decision.utility_scores,
        "decision_reason": decision.decision_reason,
        "audit_trace": trace,
    }


def execute_action_node(state: AgentState) -> Dict[str, Any]:
    """Node 5: Executes permitted action (RETRAIN / UPDATE / REUSE) and trains candidate."""
    trace = list(state.get("audit_trace", []))
    action = state["selected_action"]
    y_true = state.get("current_labels")
    cur_data = state["current_data"]

    candidate_model = None
    exec_result = {"action": action, "success": False, "status": "PENDING"}

    if action == "RETRAIN":
        if y_true is None or len(y_true) == 0:
            exec_result = {
                "action": action,
                "success": False,
                "status": "DEFERRED",
                "reason": "Labels unavailable; candidate training queued pending label arrival",
            }
        else:
            split_idx = int(len(cur_data) * 0.7)
            X_tr, y_tr = cur_data[:split_idx], y_true[:split_idx]
            X_val, y_val = cur_data[split_idx:], y_true[split_idx:]

            train_res = train_baseline_models(
                X_train=X_tr,
                y_train=y_tr,
                X_val=X_val,
                y_val=y_val,
                seed=42,
                model_names=["Random Forest"],
            )
            candidate_model = train_res["Random Forest"].model
            exec_result = {
                "action": action,
                "success": True,
                "status": "CANDIDATE_TRAINED",
                "candidate_type": candidate_model.__class__.__name__,
            }

    trace.append({"step": "execute_action", "detail": exec_result})
    return {
        "execution_result": exec_result,
        "candidate_model": candidate_model,
        "audit_trace": trace,
    }


def validate_candidate_node(state: AgentState) -> Dict[str, Any]:
    """Node 6: Holdout candidate validation gate verifying gain >= delta_margin."""
    trace = list(state.get("audit_trace", []))
    candidate = state.get("candidate_model")
    cur_data = state["current_data"]
    y_true = state.get("current_labels")
    incumbent = state["incumbent_model"]

    if candidate is None or y_true is None:
        return {
            "candidate_validation": {"passed": False, "reason": "No candidate model to validate"},
            "candidate_accepted": False,
        }

    split_idx = int(len(cur_data) * 0.7)
    X_val, y_val = cur_data[split_idx:], y_true[split_idx:]

    cand_pred = candidate.predict(X_val)
    cand_proba = candidate.predict_proba(X_val) if hasattr(candidate, "predict_proba") else None
    cand_eval = evaluate_classification(y_val, cand_pred, cand_proba, primary_metric="macro_f1")

    inc_pred = incumbent.predict(X_val)
    inc_proba = incumbent.predict_proba(X_val) if hasattr(incumbent, "predict_proba") else None
    inc_eval = evaluate_classification(y_val, inc_pred, inc_proba, primary_metric="macro_f1")

    passed, reasons, details = validate_candidate_model(
        candidate_metrics=cand_eval.metrics,
        baseline_metrics=inc_eval.metrics,
        primary_metric="macro_f1",
        min_gain_margin=0.01,
    )

    trace.append({
        "step": "validate_candidate",
        "passed": passed,
        "gain": details.get("gain", 0.0),
        "reasons": reasons,
    })

    return {
        "candidate_metrics": cand_eval.metrics,
        "candidate_validation": details,
        "candidate_accepted": passed,
        "audit_trace": trace,
    }


def generate_xai_node(state: AgentState) -> Dict[str, Any]:
    """Node 7: Computes Explainable AI evidence (SHAP, Permutation Importance, Error Slicing)."""
    trace = list(state.get("audit_trace", []))
    model = state["incumbent_model"]
    cur_data = state["current_data"]
    y_true = state.get("current_labels")
    feat_names = state.get("feature_names")

    xai_pkg = generate_xai_package(
        model=model,
        X_val=cur_data,
        y_val=y_true,
        feature_names=feat_names,
        compute_shap=True,
        compute_perm=True,
        compute_errors=True,
    )

    trace.append({
        "step": "generate_xai",
        "status": "COMPLETED",
        "top_features": xai_pkg.top_contributing_features,
    })

    return {
        "xai_evidence": xai_pkg.to_dict(),
        "audit_trace": trace,
    }


def groq_explanation_node(state: AgentState) -> Dict[str, Any]:
    """Node 8: Synthesizes evidence into natural language via Groq (with deterministic fallback)."""
    trace = list(state.get("audit_trace", []))

    payload = {
        "run_id": state.get("run_id", "run_test"),
        "model_name": state.get("model_name", "Incumbent"),
        "decision": state.get("decision", {}),
        "drift_severity": state.get("aggregate_severity", 0.0),
        "severity_category": state.get("severity_category", "low"),
        "top_drifting_features": state.get("top_drifting_features", []),
        "labels_available": state.get("labels_available", False),
        "performance_degradation": state.get("performance_degradation", 0.0),
        "candidate_validation": state.get("candidate_validation", {}),
        "xai_summary": state.get("xai_evidence", {}),
    }

    explanation_res = explain_adaptation_evidence(payload)
    trace.append({
        "step": "groq_explanation",
        "model_used": explanation_res.model_name,
        "is_llm": explanation_res.is_llm_generated,
    })

    return {
        "explanation": explanation_res.to_dict(),
        "audit_trace": trace,
    }


def audit_persistence_node(state: AgentState) -> Dict[str, Any]:
    """Node 9: Finalizes the execution trace and marks workflow run complete."""
    trace = list(state.get("audit_trace", []))
    trace.append({
        "step": "audit_persistence",
        "timestamp": time.time(),
        "status": "FINALIZED",
    })
    return {
        "audit_trace": trace,
        "completed": True,
    }
