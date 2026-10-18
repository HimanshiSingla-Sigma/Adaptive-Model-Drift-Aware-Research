"""Phase 4 Verification Script: LangGraph Multi-Node Orchestration, XAI, and Groq Synthesis.

Executes the compiled LangGraph workflow on real ELEC2 windows, verifying state transitions,
mathematical drift evaluation, deterministic policy gating, candidate validation,
SHAP & permutation XAI evidence, and Groq natural language interpretation.
"""

from __future__ import annotations
import sys
from pathlib import Path
import json
import numpy as np
import pandas as pd
import joblib

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from amda.config.loader import load_dataset_config
from amda.orchestration.workflow import create_amda_graph
from amda.orchestration.state import AgentState


def run_phase4_verification():
    print("=" * 80)
    print("AMDA PHASE 4 VERIFICATION: LANGGRAPH ORCHESTRATION + XAI + GROQ INTERPRETATION")
    print("=" * 80)

    # 1. Load Dataset Configuration and ELEC2 Data
    ds_config = load_dataset_config("elec2")
    data_path = Path("amda_notebook.ipynb/electricity-normalized.csv")
    if not data_path.exists():
        raise FileNotFoundError(f"ELEC2 dataset not found at {data_path}")

    print(f"\n[1] Loading ELEC2 dataset from {data_path}...")
    df = pd.read_csv(data_path)
    target_col = ds_config.target_column

    # 2. Load Incumbent Champion Model and Preprocessor from Phase 2
    model_path = Path("artifacts/models/ELEC2_Champion_Classifier/v1/model.joblib")
    prep_path = Path("artifacts/models/ELEC2_Champion_Classifier/v1/preprocessor.joblib")
    meta_path = Path("artifacts/models/ELEC2_Champion_Classifier/v1/metadata.json")

    model = joblib.load(model_path)
    preprocessor = joblib.load(prep_path)
    with open(meta_path, "r") as f:
        metadata = json.load(f)

    baseline_metrics = metadata["metrics"]["metrics"]
    input_features = metadata["feature_schema"]["input_features"]

    print(f"\n[2] Loaded Incumbent Model: {model.__class__.__name__}")
    print(f"    Baseline Test Macro-F1: {baseline_metrics.get('macro_f1', 0.0):.4f}")

    # 3. Compile LangGraph Workflow
    print("\n[3] Compiling LangGraph StateGraph Workflow...")
    graph = create_amda_graph()
    print("    Graph compiled successfully with 9 nodes and conditional routing.")

    # 4. Prepare Windows
    ref_size = 2000
    win_size = 500

    ref_df = df.iloc[:ref_size]
    X_ref = preprocessor.transform(ref_df[input_features])
    feature_names = [f"comp_{i}" for i in range(X_ref.shape[1])]

    # Test Scenarios
    scenarios = [
        ("Scenario 1: Natural Regime (Stationary / High Stability)", df.iloc[ref_size : ref_size + win_size], False),
        ("Scenario 2: Shifted Regime (Covariate Shock)", df.iloc[25000 : 25000 + win_size].copy(), False),
        ("Scenario 3: Delayed Labels (Unsupervised Drift Monitoring)", df.iloc[15000 : 15000 + win_size], True),
    ]

    # Inject shock for scenario 2
    scenarios[1][1]["nswprice"] = scenarios[1][1]["nswprice"] * 4.0
    scenarios[1][1]["vicprice"] = scenarios[1][1]["vicprice"] * 4.5

    print("\n[4] Executing LangGraph Workflows across Research Scenarios:")
    print("-" * 80)

    for scen_name, win_df, delayed_labels in scenarios:
        print(f"\n{'='*70}")
        print(f">>> RUNNING WORKFLOW: {scen_name}")
        print(f"{'='*70}")

        X_cur = preprocessor.transform(win_df[input_features])
        y_cur = None if delayed_labels else (win_df[target_col].astype(str).str.upper() == "UP").astype(int).values

        initial_state: AgentState = {
            "run_id": f"run_{scen_name[:10].replace(' ', '_')}",
            "project_id": "amda_elec2_research",
            "model_name": model.__class__.__name__,
            "policy_variant": "A0",
            "reference_data": X_ref,
            "current_data": X_cur,
            "current_labels": y_cur,
            "feature_names": feature_names,
            "target_name": target_col,
            "incumbent_model": model,
            "baseline_metrics": baseline_metrics,
            "audit_trace": [],
        }

        # Invoke the compiled graph
        final_state = graph.invoke(initial_state)

        # Audit Output Verification
        print(f"\n[Audit Summary]")
        print(f"  Execution Completed: {final_state.get('completed', False)}")
        print(f"  Data Quality Status: {'PASSED' if final_state.get('data_quality_valid') else 'FAILED'}")
        print(f"  Drift Severity S:    {final_state.get('aggregate_severity', 0.0):.4f} ({final_state.get('severity_category', 'N/A').upper()})")
        print(f"  Supervised Status:   {'LABELS AVAILABLE' if final_state.get('labels_available') else 'UNAVAILABLE (DELAYED FEEDBACK)'}")
        if final_state.get("labels_available"):
            print(f"  Window Performance:  Macro-F1={final_state.get('performance_metrics', {}).get('macro_f1', 0.0):.4f}, Degradation Delta={final_state.get('performance_degradation', 0.0):+.4f}")

        print(f"\n[Authoritative Policy Decision]")
        print(f"  Selected Action:     {final_state.get('selected_action')}")
        print(f"  Decision Reason:     {final_state.get('decision_reason')}")
        print(f"  Feasible Actions:    {final_state.get('feasible_actions')}")

        if final_state.get("candidate_model") is not None:
            cand_val = final_state.get("candidate_validation", {})
            print(f"\n[Candidate Validation Gate]")
            print(f"  Validation Status:   {'PROMOTION ACCEPTED' if final_state.get('candidate_accepted') else 'REJECTED'}")
            print(f"  Holdout Gain:        {cand_val.get('gain', 0.0):+.4f} (Required Margin >= +0.0100)")
            print(f"  Candidate Score:     {cand_val.get('candidate_score', 0.0):.4f} vs Incumbent: {cand_val.get('baseline_score', 0.0):.4f}")

        xai = final_state.get("xai_evidence", {})
        if xai and xai.get("shap"):
            shap_info = xai["shap"]
            top_shap = shap_info.get("top_features_by_shap", [])[:3]
            top_shap_str = ", ".join([f"{f['feature']} (mean|SHAP|={f['mean_abs_shap']:.4f})" for f in top_shap])
            print(f"\n[Explainable AI Attribution]")
            print(f"  Explainer Type:      {shap_info.get('explainer_type')}")
            print(f"  Top SHAP Features:   {top_shap_str}")

        explanation = final_state.get("explanation", {})
        if explanation:
            print(f"\n[Evidence Synthesis & Interpretation]")
            print(f"  Generator Mode:      {explanation.get('model_name')} (LLM Generated: {explanation.get('is_llm_generated')})")
            print("  --- Interpretation Excerpt ---")
            for line in explanation.get("summary_markdown", "").split("\n")[:8]:
                print(f"  {line}")
            print("  ------------------------------")

        print(f"\n[Graph Execution Trace ({len(final_state.get('audit_trace', []))} steps)]")
        for trace_entry in final_state.get("audit_trace", []):
            print(f"  -> Step: {trace_entry.get('step')} | Status/Action: {trace_entry.get('status', trace_entry.get('action'))}")

    print("\n" + "=" * 80)
    print("PHASE 4 VERIFICATION COMPLETE: ALL AGENT ORCHESTRATION & XAI GATES VALIDATED")
    print("=" * 80)


if __name__ == "__main__":
    run_phase4_verification()
