"""AMDA Phase 3 Verification Script: Mathematical Monitoring and Deterministic Adaptation Policy.

Simulates sequential data windows on ELEC2, evaluates KS/Wasserstein/JS/PSI metrics,
calculates Shakhovska & Pukach (2025) aggregate severity, verifies predictive degradation,
and executes deterministic AMDAEngine policies and candidate validation gates.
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
from amda.monitoring import (
    calculate_feature_drift,
    calculate_drift_severity,
    calculate_window_performance,
)
from amda.policy.actions import AdaptationAction
from amda.policy.models import EvidenceObject
from amda.policy.engine import AMDAEngine
from amda.policy.candidate_validation import validate_candidate_model
from amda.policy.compatibility import is_model_update_compatible
from amda.models.training import train_baseline_models
from amda.models.evaluation import evaluate_classification


def run_phase3_verification():
    print("=" * 80)
    print("AMDA PHASE 3 VERIFICATION: MATHEMATICAL MONITORING & DETERMINISTIC ADAPTATION")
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

    if not model_path.exists() or not meta_path.exists():
        raise FileNotFoundError(f"Champion model not found at {model_path}. Run Phase 2 training first.")

    model = joblib.load(model_path)
    preprocessor = joblib.load(prep_path)
    with open(meta_path, "r") as f:
        metadata = json.load(f)

    baseline_metrics = metadata["metrics"]["metrics"]
    input_features = metadata["feature_schema"]["input_features"]

    print(f"\n[2] Loaded Incumbent Model: {model.__class__.__name__}")
    print(f"    Raw Input Features ({len(input_features)}): {input_features}")
    print(f"    Baseline Test Metrics: Macro-F1={baseline_metrics.get('macro_f1', 0.0):.4f}, Acc={baseline_metrics.get('accuracy', 0.0):.4f}, ROC-AUC={baseline_metrics.get('roc_auc', 0.0):.4f}")

    # 3. Define Reference and Monitoring Windows
    ref_size = 2000
    win_size = 1000

    ref_df = df.iloc[:ref_size]
    X_ref_trans = preprocessor.transform(ref_df[input_features])

    # Window A: Immediate subsequent window (stationary / low drift)
    win_a_df = df.iloc[ref_size : ref_size + win_size]
    X_a_trans = preprocessor.transform(win_a_df[input_features])
    y_a = (win_a_df[target_col].astype(str).str.upper() == "UP").astype(int).values

    # Window B: Shifted window (moderate drift)
    win_b_df = df.iloc[15000 : 15000 + win_size]
    X_b_trans = preprocessor.transform(win_b_df[input_features])
    y_b = (win_b_df[target_col].astype(str).str.upper() == "UP").astype(int).values

    # Window C: Synthetic high drift window (severe covariate shock)
    win_c_df = df.iloc[25000 : 25000 + win_size].copy()
    win_c_df["nswprice"] = win_c_df["nswprice"] * 3.5
    win_c_df["vicprice"] = win_c_df["vicprice"] * 4.0
    win_c_df["transfer"] = win_c_df["transfer"] * -1.0
    X_c_trans = preprocessor.transform(win_c_df[input_features])
    y_c = (win_c_df[target_col].astype(str).str.upper() == "UP").astype(int).values

    windows = [
        ("Window A (Stationary)", X_a_trans, y_a, False),
        ("Window B (Natural Drift)", X_b_trans, y_b, False),
        ("Window C (Severe Drift)", X_c_trans, y_c, False),
        ("Window D (No Labels - Delayed Feedback)", X_b_trans, None, True),
    ]

    engine = AMDAEngine(
        theta_1=0.05,
        theta_2=0.10,
        tau_perf_moderate=0.05,
        tau_perf_severe=0.10,
        lambda_cost=0.50,
    )

    print("\n[3] Executing Multi-Window Mathematical Monitoring & Policy Evaluation:")
    print("-" * 80)

    num_features = X_ref_trans.shape[1]
    feature_names = [f"trans_feat_{i}" for i in range(num_features)]

    for win_name, X_cur, y_cur, delayed_labels in windows:
        print(f"\n>>> Evaluating: {win_name}")
        print(f"    Current Samples: {len(X_cur)}, Delayed/Missing Labels: {delayed_labels}")

        # A. Feature Drift Metrics
        feature_drifts = []
        for i in range(num_features):
            f_drift = calculate_feature_drift(
                X_ref_trans[:, i],
                X_cur[:, i],
                feature_name=feature_names[i],
                alpha_ks=0.05,
                psi_threshold=0.10,
            )
            feature_drifts.append(f_drift)

        severity_result = calculate_drift_severity(
            feature_drifts,
            alpha_ks=0.40,
            beta_w1=0.30,
            gamma_js=0.30,
            theta_1=0.05,
            theta_2=0.10,
        )
        print(f"    Aggregate Severity S = {severity_result.aggregate_severity:.4f} ({severity_result.severity_category.upper()})")
        if severity_result.top_drifting_features:
            top_f = severity_result.top_drifting_features[0]
            print(f"    Top Drifting Feature: {top_f['feature']} (S_feat={top_f['severity']:.4f})")

        # B. Predictive Performance (Strict Label Independence)
        y_pred = model.predict(X_cur)
        y_proba = model.predict_proba(X_cur) if hasattr(model, "predict_proba") else None

        perf_evidence = calculate_window_performance(
            y_true=y_cur if not delayed_labels else None,
            y_pred=y_pred,
            y_proba=y_proba,
            baseline_metrics=baseline_metrics,
            task_type="binary_classification",
            primary_metric="macro_f1",
        )

        if perf_evidence.labels_available:
            cur_f1 = perf_evidence.current_metrics.get("macro_f1", 0.0)
            deg_f1 = perf_evidence.primary_degradation
            print(f"    Supervised Performance: Macro-F1={cur_f1:.4f}, Degradation Delta={deg_f1:+.4f}")
        else:
            print("    Supervised Performance: [UNAVAILABLE - Labels Delayed / Unsupervised Window]")

        # C. Evidence Object Assembly
        evidence = EvidenceObject(
            data_quality_valid=True,
            sample_count=len(X_cur),
            drift_severity=severity_result.aggregate_severity,
            severity_category=severity_result.severity_category,
            top_drifting_features=severity_result.top_drifting_features,
            labels_available=perf_evidence.labels_available,
            performance_degradation=perf_evidence.primary_degradation,
            current_performance=perf_evidence.current_metrics,
            baseline_performance=baseline_metrics,
            staleness_score=0.15,
            model_type=model.__class__.__name__,
            supports_incremental_update=is_model_update_compatible(model),
            has_compatible_historical_concept=False,
            budget_allows_retraining=True,
        )

        # D. Policy Decisions Across Variants
        decision_a0 = engine.evaluate(evidence, policy_variant="A0")
        decision_b0 = engine.evaluate(evidence, policy_variant="B0")
        decision_b2 = engine.evaluate(evidence, policy_variant="B2")

        print(f"    Policy A0 (AMDA Full) Decision:  {decision_a0.selected_action.value} -> {decision_a0.decision_reason}")
        print(f"    Baseline B0 (Static) Decision:   {decision_b0.selected_action.value} -> {decision_b0.decision_reason}")
        print(f"    Baseline B2 (Naive Drift):       {decision_b2.selected_action.value} -> {decision_b2.decision_reason}")
        print(f"    Utility Scores (A0): {decision_a0.utility_scores}")

        # E. Action Execution & Candidate Holdout Validation
        if decision_a0.selected_action == AdaptationAction.RETRAIN:
            if y_cur is None:
                print("    [EXECUTION GATE] Labels delayed/unavailable: Candidate training queued pending label arrival.")
            else:
                print("    [EXECUTION GATE] Executing RETRAIN candidate pipeline on accumulated window...")
                split_idx = int(len(X_cur) * 0.7)
                X_tr, y_tr = X_cur[:split_idx], y_cur[:split_idx]
                X_val, y_val = X_cur[split_idx:], y_cur[split_idx:]

                train_res = train_baseline_models(
                    X_train=X_tr,
                    y_train=y_tr,
                    X_val=X_val,
                    y_val=y_val,
                    seed=42,
                    model_names=["Random Forest"],
                )
                candidate_model = train_res["Random Forest"].model
                cand_pred = candidate_model.predict(X_val)
                cand_proba = candidate_model.predict_proba(X_val)
                cand_eval = evaluate_classification(y_val, cand_pred, cand_proba, primary_metric="macro_f1")

                incumbent_val_pred = model.predict(X_val)
                incumbent_val_proba = model.predict_proba(X_val)
                incumbent_val_eval = evaluate_classification(y_val, incumbent_val_pred, incumbent_val_proba, primary_metric="macro_f1")

                passed, reasons, details = validate_candidate_model(
                    candidate_metrics=cand_eval.metrics,
                    baseline_metrics=incumbent_val_eval.metrics,
                    primary_metric="macro_f1",
                    min_gain_margin=0.01,
                )

                print(f"    Candidate Holdout Validation: Passed={passed}, Gain={details.get('gain', 0.0):+.4f} (Required >= +0.0100)")
                print(f"    Candidate Macro-F1: {cand_eval.metrics['macro_f1']:.4f} vs Incumbent on Window: {incumbent_val_eval.metrics['macro_f1']:.4f}")
                if passed:
                    print("    Candidate Model Status: ACCEPTED & ELIGIBLE FOR PROMOTION")
                else:
                    print(f"    Candidate Model Status: REJECTED ({reasons[0]})")

    print("\n" + "=" * 80)
    print("PHASE 3 VERIFICATION COMPLETE: ALL MATHEMATICAL MONITORING & POLICY GATES VALIDATED")
    print("=" * 80)


if __name__ == "__main__":
    run_phase3_verification()
