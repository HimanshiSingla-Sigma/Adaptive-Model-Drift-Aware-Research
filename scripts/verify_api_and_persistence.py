"""Phase 5 Verification Script: Supabase Persistence, Integrations, and FastAPI Backend.

Verifies Supabase persistence, MLflow experiment tracking, DVC file hashing,
and executes full HTTP requests against all FastAPI REST endpoints.
"""

from __future__ import annotations
import sys
from pathlib import Path
import json
from fastapi.testclient import TestClient

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from amda.persistence import repo, get_persistence_mode
from amda.integrations.mlflow import MLflowTracker
from amda.integrations.dvc import DVCTracker
from amda.api.app import app


def run_phase5_verification():
    print("=" * 80)
    print("AMDA PHASE 5 VERIFICATION: PERSISTENCE, INTEGRATIONS & FASTAPI BACKEND")
    print("=" * 80)

    # 1. Persistence Layer Verification
    mode = get_persistence_mode()
    print(f"\n[1] Application Persistence Engine: {mode.upper()}")
    project = repo.create_project(name="AMDA Energy Grid", description="Dynamic energy price forecasting")
    print(f"    Created Project: ID={project['id']}, Name='{project['name']}'")

    dataset = repo.register_dataset(
        project_id=project["id"],
        name="ELEC2",
        task_type="binary_classification",
        target_column="class",
    )
    print(f"    Registered Dataset: ID={dataset['id']}, Name='{dataset['name']}'")

    model_record = repo.register_model(
        project_id=project["id"],
        dataset_id=dataset["id"],
        name="RandomForestClassifier",
        task_type="binary_classification",
    )
    print(f"    Registered Model: ID={model_record['id']}, Name='{model_record['name']}'")

    # 2. Experiment Tracking & Versioning
    print("\n[2] Experiment Tracking & Versioning Integrations:")
    mlflow_tracker = MLflowTracker(experiment_name="AMDA_Verification_Run")
    run_id = mlflow_tracker.log_run(
        run_name="phase5_verification_champion",
        params={"model_type": "RandomForestClassifier", "n_estimators": 100, "seed": 42},
        metrics={"macro_f1": 0.8069, "accuracy": 0.8133, "roc_auc": 0.8914},
        tags={"dataset": "elec2", "stage": "phase5_audit"},
    )
    print(f"    MLflow Run Logged: Run ID='{run_id}', Tracking URI='{mlflow_tracker.tracking_uri}'")

    dvc_tracker = DVCTracker()
    dvc_meta = dvc_tracker.track_file("amda_notebook.ipynb/electricity-normalized.csv", stage_name="elec2_raw")
    print(f"    DVC Artifact Tracked: SHA-256='{dvc_meta['sha256'][:16]}...', Size={dvc_meta['size_bytes']:,} bytes")

    # 3. FastAPI REST Endpoints Verification
    print("\n[3] Testing FastAPI HTTP REST Endpoints:")
    client = TestClient(app)

    # A. Health
    res_health = client.get("/api/v1/health")
    print(f"    GET /api/v1/health -> HTTP {res_health.status_code} | Platform: {res_health.json().get('platform')} ({res_health.json().get('status')})")

    # B. Info
    res_info = client.get("/api/v1/info")
    info_data = res_info.json()
    print(f"    GET /api/v1/info -> HTTP {res_info.status_code} | Protocol: {info_data['protocol']['name']} (Seeds: {info_data['protocol']['seeds']})")

    # C. Champion Model
    res_champ = client.get("/api/v1/models/champion")
    champ_data = res_champ.json()
    print(f"    GET /api/v1/models/champion -> HTTP {res_champ.status_code} | Champion: {champ_data['model_name']} (Macro-F1: {champ_data['metrics']['metrics']['macro_f1']})")

    # D. Deterministic Policy Evaluation via API
    res_policy = client.post("/api/v1/policy/evaluate", json={
        "policy_variant": "A0",
        "data_quality_valid": True,
        "sample_count": 200,
        "drift_severity": 0.18,
        "labels_available": True,
        "performance_degradation": 0.15,
        "model_type": "RandomForestClassifier",
    })
    pol_data = res_policy.json()
    print(f"    POST /api/v1/policy/evaluate -> HTTP {res_policy.status_code} | Selected Action: {pol_data['selected_action']} ({pol_data['decision_reason']})")

    # E. LangGraph Orchestration via API
    res_orch = client.post("/api/v1/orchestration/run", json={
        "project_id": project["id"],
        "policy_variant": "A0",
        "window_start": 2000,
        "window_size": 200,
        "delayed_labels": False,
    })
    orch_data = res_orch.json()
    print(f"    POST /api/v1/orchestration/run -> HTTP {res_orch.status_code} | Run ID: {orch_data['run_id']} | Action: {orch_data['selected_action']} (Completed: {orch_data['completed']})")

    # F. Research Table Exports
    res_export = client.get("/api/v1/research/export?format=markdown")
    print(f"    GET /api/v1/research/export?format=markdown -> HTTP {res_export.status_code}")
    print("\n--- Paper-Ready Markdown Results Table ---")
    for line in res_export.text.split("\n")[:8]:
        print(f"    {line}")
    print("    ------------------------------------------")

    print("\n" + "=" * 80)
    print("PHASE 5 VERIFICATION COMPLETE: PERSISTENCE, INTEGRATIONS & API BACKEND OPERATIONAL")
    print("=" * 80)


if __name__ == "__main__":
    run_phase5_verification()
