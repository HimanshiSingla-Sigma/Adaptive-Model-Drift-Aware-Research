"""LangGraph Agentic Orchestration API Endpoints."""

from __future__ import annotations
from fastapi import APIRouter, HTTPException, Depends
from typing import Dict, Any, List, Optional
import uuid
import json
import numpy as np
import pandas as pd
from pathlib import Path
import joblib
from pydantic import BaseModel, Field

from ...orchestration.state import AgentState
from ...persistence import repo
from ..security import AuthUser, get_current_user, verify_project_ownership

router = APIRouter(prefix="/orchestration", tags=["Agent Orchestration"])

# Lazy singleton for LangGraph compilation to optimize startup
_AMDA_GRAPH = None


def get_amda_graph():
    global _AMDA_GRAPH
    if _AMDA_GRAPH is None:
        from ...orchestration.workflow import create_amda_graph
        _AMDA_GRAPH = create_amda_graph()
    return _AMDA_GRAPH


class TriggerWorkflowRequest(BaseModel):
    project_id: str = "default_project"
    policy_variant: str = "A0"
    window_start: int = 2000
    window_size: int = 500
    delayed_labels: bool = False


@router.post("/run")
def trigger_workflow_run(
    req: TriggerWorkflowRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Executes the complete LangGraph multi-node workflow on a data window with project verification."""
    if req.project_id and req.project_id != "default_project":
        verify_project_ownership(req.project_id, user, required_role="editor")
    else:
        user_projs = repo.select("projects", filters={"owner_id": user.id})
        if user_projs:
            req.project_id = str(user_projs[0]["id"])
        else:
            created = repo.create_project(name=f"{user.display_name}'s MLOps Workspace", owner_id=user.id)
            req.project_id = str(created["id"])
    data_path = Path("amda_notebook.ipynb/electricity-normalized.csv")
    model_path = Path("artifacts/models/ELEC2_Champion_Classifier/v1/model.joblib")
    prep_path = Path("artifacts/models/ELEC2_Champion_Classifier/v1/preprocessor.joblib")
    meta_path = Path("artifacts/models/ELEC2_Champion_Classifier/v1/metadata.json")

    if not data_path.exists() or not model_path.exists():
        raise HTTPException(status_code=500, detail="ELEC2 benchmark dataset or champion model missing")

    df = pd.read_csv(data_path)
    model = joblib.load(model_path)
    preprocessor = joblib.load(prep_path)
    with open(meta_path, "r") as f:
        meta = json.load(f)

    input_features = meta["feature_schema"]["input_features"]
    baseline_metrics = meta["metrics"]["metrics"]

    # Transform reference
    X_ref = preprocessor.transform(df.iloc[:2000][input_features])
    feature_names = [f"comp_{i}" for i in range(X_ref.shape[1])]

    # Current window slice
    win_df = df.iloc[req.window_start : req.window_start + req.window_size]
    X_cur = preprocessor.transform(win_df[input_features])
    y_cur = None if req.delayed_labels else (win_df["class"].astype(str).str.upper() == "UP").astype(int).values

    run_id = f"run_{uuid.uuid4().hex[:12]}"

    initial_state: AgentState = {
        "run_id": run_id,
        "project_id": req.project_id,
        "model_name": model.__class__.__name__,
        "policy_variant": req.policy_variant,
        "reference_data": X_ref,
        "current_data": X_cur,
        "current_labels": y_cur,
        "feature_names": feature_names,
        "target_name": "class",
        "incumbent_model": model,
        "baseline_metrics": baseline_metrics,
        "audit_trace": [],
    }

    graph = get_amda_graph()
    final_state = graph.invoke(initial_state)

    response_payload = {
        "run_id": run_id,
        "completed": final_state.get("completed", False),
        "data_quality_valid": final_state.get("data_quality_valid", False),
        "aggregate_severity": final_state.get("aggregate_severity", 0.0),
        "severity_category": final_state.get("severity_category", "low"),
        "labels_available": final_state.get("labels_available", False),
        "performance_degradation": final_state.get("performance_degradation", 0.0),
        "selected_action": final_state.get("selected_action", "SKIP"),
        "decision_reason": final_state.get("decision_reason", ""),
        "candidate_accepted": final_state.get("candidate_accepted", False),
        "candidate_validation": final_state.get("candidate_validation"),
        "xai_summary": final_state.get("xai_evidence"),
        "explanation": final_state.get("explanation"),
        "audit_trace": final_state.get("audit_trace", []),
    }

    # Store run record in repository
    repo.store_workflow_run(
        run_id=run_id,
        project_id=req.project_id,
        model_name=model.__class__.__name__,
        status="COMPLETED" if response_payload["completed"] else "FAILED",
        state_snapshot=response_payload,
    )

    return response_payload


@router.get("/runs/{run_id}")
def get_workflow_run(
    run_id: str,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Retrieves an existing workflow run execution trace and results with project verification."""
    run = repo.get_by_id("workflow_runs", run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Workflow run '{run_id}' not found")

    if run.get("project_id"):
        verify_project_ownership(run["project_id"], user, required_role="viewer")

    return run
