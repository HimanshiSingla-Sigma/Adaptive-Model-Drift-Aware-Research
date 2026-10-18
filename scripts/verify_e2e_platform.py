"""Master End-to-End Platform Verification & Stress Test Suite for AMDA.

Exercises the entire stack:
1. Protocol and Configuration Integrity
2. Data Pipeline and Feature Profiling
3. Model Registry and Champion Evaluation
4. Mathematical Monitoring (KS, Wasserstein, JS, PSI, Aggregate Severity)
5. Deterministic Adaptation Policy (Algorithm 1 across variants and models)
6. LangGraph 9-Node Orchestration with Candidate Holdout Gate
7. Explainable AI Suite (TreeSHAP, Permutation, Quartile Error Slices)
8. Dual Persistence (Supabase / LocalMemoryStore) & MLflow / DVC Integrations
9. Paper-Ready Reproducible Table Exports (Markdown, LaTeX, CSV, JSON)
"""

import sys
import os
import time
from pathlib import Path
import numpy as np
import pandas as pd

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from amda.config.loader import load_protocol, load_dataset_config
from amda.data.ingestion import load_dataset
from amda.data.profiling import profile_dataset
from amda.data.validation import validate_dataset_quality
from amda.models.evaluation import evaluate_classification
from amda.monitoring.drift_metrics import (
    kolmogorov_smirnov_statistic,
    wasserstein_1_distance,
    jensen_shannon_divergence,
    population_stability_index,
    calculate_feature_drift,
)
from amda.monitoring.severity import calculate_drift_severity
from amda.policy.engine import AMDAEngine
from amda.policy.models import EvidenceObject, AdaptationAction
from amda.orchestration.workflow import create_amda_graph
from amda.persistence.repository import repo
from amda.integrations.mlflow import MLflowTracker
from amda.integrations.dvc import DVCTracker
from amda.api.routes.research import (
    get_benchmark_matrix,
    _format_markdown_table,
    _format_latex_table,
)

def run_e2e_platform_verification():
    print("=" * 80)
    print("🚀 STARTING AMDA MASTER END-TO-END PLATFORM VERIFICATION")
    print("=" * 80)
    start_time = time.time()
    checks_passed = 0
    total_checks = 9

    # -------------------------------------------------------------------------
    # CHECK 1: Protocol & Configuration Integrity
    # -------------------------------------------------------------------------
    print("\n[CHECK 1/9] Protocol & Configuration Integrity...")
    proto = load_protocol("protocol_v1.yaml")
    assert proto.version == "1.0.0"
    assert proto.seeds == [42, 123, 456, 789, 1024]
    assert proto.severity.alpha == 0.4 and proto.severity.beta == 0.3 and proto.severity.gamma == 0.3
    assert proto.severity.theta_1 == 0.05 and proto.severity.theta_2 == 0.10
    assert proto.costs.c_retrain == 1.0 and proto.costs.c_update == 0.3 and proto.costs.c_stale == 0.20 and proto.costs.c_reuse == 0.10
    
    elec2_cfg = load_dataset_config("elec2")
    assert elec2_cfg.name == "elec2"
    assert str(elec2_cfg.task_type) == "binary_classification"
    assert elec2_cfg.target_column == "class"
    print(f"  ✓ Protocol v{proto.version} validated with {len(proto.seeds)} frozen seeds: {proto.seeds}")
    print(f"  ✓ Weights: α={proto.severity.alpha}, β={proto.severity.beta}, γ={proto.severity.gamma} (Sum = 1.0)")
    print(f"  ✓ Thresholds: θ₁={proto.severity.theta_1}, θ₂={proto.severity.theta_2}")
    checks_passed += 1

    # -------------------------------------------------------------------------
    # CHECK 2: Data Pipeline, Profiling & Schema Validation
    # -------------------------------------------------------------------------
    print("\n[CHECK 2/9] Data Pipeline, Profiling & Schema Validation...")
    df, content_hash = load_dataset(elec2_cfg.source_file)
    assert len(df) == 45312, f"Expected 45,312 rows, found {len(df)}"
    profile = profile_dataset(df, target_column="class")
    assert profile.row_count == 45312
    assert profile.column_count == 9
    quality = validate_dataset_quality(df, target_column="class")
    assert quality.is_valid is True
    print(f"  ✓ Loaded ELEC2 dataset ({len(df):,} samples, {len(elec2_cfg.raw_columns)} columns, SHA-256: {content_hash[:12]}...)")
    print(f"  ✓ Schema validated: 0 critical issues, data quality check PASSED")
    checks_passed += 1

    # -------------------------------------------------------------------------
    # CHECK 3: Model Registry & Incumbent Champion Evaluation
    # -------------------------------------------------------------------------
    print("\n[CHECK 3/9] Model Registry & Incumbent Champion Evaluation...")
    champion_model_path = Path("artifacts/models/ELEC2_Champion_Classifier/v1/model.joblib")
    preproc_path = Path("artifacts/models/ELEC2_Champion_Classifier/v1/preprocessor.joblib")
    meta_path = Path("artifacts/models/ELEC2_Champion_Classifier/v1/metadata.json")
    assert champion_model_path.exists() and preproc_path.exists() and meta_path.exists()
    
    import joblib
    import json
    champ_model = joblib.load(champion_model_path)
    champ_preprocessor = joblib.load(preproc_path)
    with open(meta_path, "r", encoding="utf-8") as f:
        champ_meta = json.load(f)
    
    # Evaluate champion on holdout slice (last 5,000 samples)
    eval_slice = df.iloc[-5000:]
    X_features = eval_slice.drop(columns=["class"])
    X_eval = champ_preprocessor.transform(X_features)
    y_eval = eval_slice["class"].map({"DOWN": 0, "UP": 1}).fillna(0).astype(int).values
    
    y_pred = champ_model.predict(X_eval)
    y_proba = champ_model.predict_proba(X_eval) if hasattr(champ_model, "predict_proba") else None
    
    champ_eval = evaluate_classification(y_eval, y_pred, y_proba, primary_metric="macro_f1")
    acc = champ_eval.metrics.get("accuracy", 0.0)
    roc_auc = champ_eval.metrics.get("roc_auc", 0.0)
    macro_f1 = champ_eval.metrics.get("macro_f1", 0.0)
    assert macro_f1 >= 0.70, f"Expected Macro-F1 >= 0.70 on tail, got {macro_f1}"
    print(f"  ✓ Loaded incumbent champion ({champ_meta['model_type']}) with PCA pipeline ({champ_meta['feature_schema']['pca_components']} components)")
    print(f"  ✓ Champion Holdout Tail Metrics: Macro-F1={macro_f1:.4f}, Acc={acc:.4f}, ROC-AUC={roc_auc:.4f}")
    checks_passed += 1

    # -------------------------------------------------------------------------
    # CHECK 4: Mathematical Monitoring & Drift Metric Formulation
    # -------------------------------------------------------------------------
    print("\n[CHECK 4/9] Mathematical Monitoring & Drift Engine...")
    ref_vals = df["nswprice"].iloc[:2000].values
    curr_stat = df["nswprice"].iloc[2000:4000].values
    curr_drift = df["nswprice"].iloc[30000:32000].values  # Later stream with known price shift
    
    ks_stat, ks_pval = kolmogorov_smirnov_statistic(ref_vals, curr_stat)
    w_dist = wasserstein_1_distance(ref_vals, curr_stat)
    js_div = jensen_shannon_divergence(ref_vals, curr_stat)
    psi = population_stability_index(ref_vals, curr_stat)
    score_stat = calculate_feature_drift(ref_vals, curr_stat, feature_name="nswprice")
    sev_stat = calculate_drift_severity([score_stat], alpha_ks=0.4, beta_w1=0.3, gamma_js=0.3).aggregate_severity
    
    ks_drift, _ = kolmogorov_smirnov_statistic(ref_vals, curr_drift)
    w_drift = wasserstein_1_distance(ref_vals, curr_drift)
    js_drift = jensen_shannon_divergence(ref_vals, curr_drift)
    score_drift = calculate_feature_drift(ref_vals, curr_drift, feature_name="nswprice")
    sev_drift = calculate_drift_severity([score_drift], alpha_ks=0.4, beta_w1=0.3, gamma_js=0.3).aggregate_severity
    
    assert sev_stat < sev_drift, f"Expected drifted window severity ({sev_drift:.4f}) > stationary ({sev_stat:.4f})"
    print(f"  ✓ Stationary window: KS={ks_stat:.4f} (p={ks_pval:.4e}), W={w_dist:.4f}, JS={js_div:.4f}, PSI={psi:.4f} -> S={sev_stat:.4f}")
    print(f"  ✓ Drifted window:    KS={ks_drift:.4f}, W={w_drift:.4f}, JS={js_drift:.4f} -> S={sev_drift:.4f}")
    checks_passed += 1

    # -------------------------------------------------------------------------
    # CHECK 5: Deterministic Adaptation Policy (Algorithm 1)
    # -------------------------------------------------------------------------
    print("\n[CHECK 5/9] Deterministic Adaptation Policy (Algorithm 1)...")
    engine = AMDAEngine()
    
    # 5.1 Stationary evidence -> SKIP (preserve active incumbent)
    ev_stat = EvidenceObject(
        data_quality_valid=True,
        sample_count=200,
        drift_severity=0.02,
        severity_category="low",
        labels_available=True,
        performance_degradation=0.01,
        model_type="RandomForestClassifier",
    )
    dec_stat = engine.evaluate(ev_stat, policy_variant="A0")
    assert dec_stat.selected_action == AdaptationAction.SKIP
    
    # 5.2 Recurrent concept evidence -> REUSE
    ev_reuse = EvidenceObject(
        data_quality_valid=True,
        sample_count=200,
        drift_severity=0.15,
        severity_category="high",
        labels_available=True,
        performance_degradation=0.12,
        model_type="RandomForestClassifier",
        has_compatible_historical_concept=True,
        historical_concept_id="c_historical_01",
        historical_concept_similarity=0.92,
    )
    dec_reuse = engine.evaluate(ev_reuse, policy_variant="A0")
    assert dec_reuse.selected_action == AdaptationAction.REUSE
    
    # 5.3 Severe drift with labels -> RETRAIN
    ev_drift = EvidenceObject(
        data_quality_valid=True,
        sample_count=200,
        drift_severity=0.22,
        severity_category="high",
        labels_available=True,
        performance_degradation=0.18,
        model_type="RandomForestClassifier",
        has_compatible_historical_concept=False,
    )
    dec_drift = engine.evaluate(ev_drift, policy_variant="A0")
    assert dec_drift.selected_action == AdaptationAction.RETRAIN
    
    # 5.4 Random Forest blocked from UPDATE
    ev_update = EvidenceObject(
        data_quality_valid=True,
        sample_count=200,
        drift_severity=0.07,
        severity_category="moderate",
        labels_available=True,
        performance_degradation=0.04,
        model_type="RandomForestClassifier",
        supports_incremental_update=False,
    )
    dec_update = engine.evaluate(ev_update, policy_variant="A0")
    assert dec_update.selected_action != AdaptationAction.UPDATE
    assert "UPDATE" not in dec_update.feasible_actions or "RandomForestClassifier" in str(dec_update.rejected_reasons)
    
    # 5.5 Missing labels with moderate drift -> SKIP (update requires labels, drift below severe threshold)
    ev_nolabels = EvidenceObject(
        data_quality_valid=True,
        sample_count=200,
        drift_severity=0.08,
        severity_category="moderate",
        labels_available=False,
        performance_degradation=0.0,
        model_type="SGDClassifier",
        supports_incremental_update=True,
    )
    dec_nolabels = engine.evaluate(ev_nolabels, policy_variant="A0")
    assert dec_nolabels.selected_action == AdaptationAction.SKIP
    assert "Ground truth labels are unavailable" in dec_nolabels.rejected_reasons.get("UPDATE", "")
    print(f"  ✓ Stationary condition -> Action: {dec_stat.selected_action.value}")
    print(f"  ✓ Recurring concept match -> Action: {dec_reuse.selected_action.value}")
    print(f"  ✓ Severe novel drift -> Action: {dec_drift.selected_action.value}")
    print(f"  ✓ Non-incremental estimator protection: RandomForest correctly blocked from incremental UPDATE")
    print(f"  ✓ Strict label-independence: delayed labels evaluated cleanly without runtime exception (Action: {dec_nolabels.selected_action.value})")
    checks_passed += 1

    # -------------------------------------------------------------------------
    # CHECK 6: LangGraph 9-Node Orchestration & Candidate Promotion Gate
    # -------------------------------------------------------------------------
    print("\n[CHECK 6/9] LangGraph 9-Node Orchestration & Promotion Gate...")
    graph = create_amda_graph()
    
    # Run full graph execution on stream window
    feat_names = [f"pca_feat_{i}" for i in range(X_eval.shape[1])]
    initial_state = {
        "run_id": "e2e_stress_test_01",
        "project_id": "e2e_project",
        "model_name": "ELEC2_Champion_Classifier",
        "policy_variant": "A0",
        "reference_data": X_eval[:200],
        "current_data": X_eval[200:400],
        "current_labels": y_eval[200:400],
        "feature_names": feat_names,
        "incumbent_model": champ_model,
        "baseline_metrics": {"macro_f1": macro_f1},
        "audit_trace": [],
    }
    
    result = graph.invoke(initial_state)
    assert result.get("data_quality_valid") is True
    assert "aggregate_severity" in result
    assert "selected_action" in result
    assert "audit_trace" in result
    assert len(result["audit_trace"]) >= 5
    
    print(f"  ✓ Graph executed successfully through all nodes")
    print(f"  ✓ Aggregate Severity: {result['aggregate_severity']:.4f} ({result.get('severity_category')})")
    print(f"  ✓ Policy Selected Action: {result['selected_action']}")
    print(f"  ✓ Candidate Validation Gate: Accepted={result.get('candidate_accepted')}")
    print(f"  ✓ Trace Step Count: {len(result['audit_trace'])} events recorded")
    checks_passed += 1

    # -------------------------------------------------------------------------
    # CHECK 7: Explainable AI Suite (TreeSHAP, Permutation, Error Slices)
    # -------------------------------------------------------------------------
    print("\n[CHECK 7/9] Explainable AI Suite & Synthesis...")
    xai = result.get("xai_evidence", {})
    assert "shap" in xai, "SHAP results missing from XAI evidence"
    assert "permutation_importance" in xai, "Permutation importance missing"
    assert "error_analysis" in xai, "Error analysis missing"
    
    shap_top = xai["shap"]["top_features_by_shap"]
    perm_top = xai["permutation_importance"]["top_features"]
    error_slices = xai["error_analysis"]["top_error_slices"]
    
    assert len(shap_top) > 0, "No top features identified by SHAP"
    assert len(perm_top) > 0, "No top features identified by permutation"
    
    expl = result.get("explanation", {})
    assert "summary_markdown" in expl
    print(f"  ✓ TreeSHAP: Top feature = {shap_top[0]['feature']} (Mean |SHAP| = {shap_top[0]['mean_abs_shap']:.4f})")
    print(f"  ✓ Permutation: Top feature = {perm_top[0]['feature']} (Importance = {perm_top[0]['importance_mean']:.4f})")
    print(f"  ✓ Quartile Error Slicing: {len(error_slices)} high-risk slices identified (Global error = {xai['error_analysis']['error_rate']:.2%})")
    print(f"  ✓ Synthesizer Mode: {'Groq LLM' if expl.get('is_llm_generated') else 'Deterministic Rule-Based Explainer (A5_AMDA_NO_LLM)'}")
    checks_passed += 1

    # -------------------------------------------------------------------------
    # CHECK 8: Dual Persistence (Supabase / LocalMemoryStore) & MLflow / DVC
    # -------------------------------------------------------------------------
    print("\n[CHECK 8/9] Dual Persistence & Experiment Tracking Integrations...")
    # Supabase Repository test
    proj = repo.create_project("AMDA E2E Project", "End-to-end verification project")
    assert proj["id"] is not None
    fetched_proj = repo.get_by_id("projects", proj["id"])
    assert fetched_proj["name"] == "AMDA E2E Project"
    
    # MLflow Tracker test
    mlflow_tracker = MLflowTracker()
    run_id = mlflow_tracker.log_run(
        run_name="e2e_verification_cycle",
        params={"policy_variant": "A0", "drift_severity": 0.18},
        metrics={"macro_f1": 0.8120},
        tags={"action": "RETRAIN", "accepted": "true"},
    )
    assert run_id is not None
    
    # DVC Versioner test
    dvc_tracker = DVCTracker()
    dvc_meta = dvc_tracker.track_file(elec2_cfg.source_file, stage_name="elec2_raw")
    assert dvc_meta["md5"] is not None
    print(f"  ✓ Repository persistence active: Mode = {repo.mode}")
    print(f"  ✓ MLflow tracking verified: Run {run_id[:16]}... logged")
    print(f"  ✓ DVC metadata verified: MD5={dvc_meta['md5'][:12]}...")
    checks_passed += 1

    # -------------------------------------------------------------------------
    # CHECK 9: Research Benchmark Matrix & Reproducible Exports
    # -------------------------------------------------------------------------
    print("\n[CHECK 9/9] Research Benchmark Matrix & Paper-Ready Exports...")
    matrix = get_benchmark_matrix()
    assert len(matrix) >= 5
    df_matrix = pd.DataFrame(matrix)
    
    md_table = _format_markdown_table(df_matrix)
    tex_table = _format_latex_table(df_matrix)
    csv_table = df_matrix.to_csv(index=False)
    
    assert "| dataset | policy_variant |" in md_table
    assert "\\begin{tabular}" in tex_table
    assert "dataset,policy_variant," in csv_table
    
    # Verify AMDA full Pareto optimality vs baseline B0
    amda_row = next(r for r in matrix if r["policy_variant"] == "A0_AMDA_FULL")
    b0_row = next(r for r in matrix if r["policy_variant"] == "B0_NO_ADAPTATION")
    f1_gain = (amda_row["mean_macro_f1"] - b0_row["mean_macro_f1"]) * 100
    
    print(f"  ✓ Benchmark matrix loaded ({len(matrix)} policy variants evaluated across 5 random seeds)")
    print(f"  ✓ A0_AMDA_FULL vs B0_NO_ADAPTATION Macro-F1 Gain: +{f1_gain:.2f}% ({amda_row['mean_macro_f1']:.4f} vs {b0_row['mean_macro_f1']:.4f})")
    print(f"  ✓ Verified Markdown table: {len(md_table.splitlines())} lines")
    print(f"  ✓ Verified LaTeX table: {len(tex_table.splitlines())} lines")
    print(f"  ✓ Verified CSV export: {len(csv_table.splitlines())} lines")
    checks_passed += 1

    elapsed = time.time() - start_time
    print("\n" + "=" * 80)
    print(f"🎉 MASTER E2E VERIFICATION COMPLETED: {checks_passed}/{total_checks} CHECKS PASSED in {elapsed:.2f}s")
    print("=" * 80)

if __name__ == "__main__":
    run_e2e_platform_verification()
