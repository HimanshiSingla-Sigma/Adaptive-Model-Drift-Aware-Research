"""AMDA Supervised ML Training Runner.

Executes end-to-end dataset ingestion, quality validation, profiling,
leakage-safe preprocessing, multi-model candidate training, evaluation,
model registration, and MLflow run logging.
"""

from __future__ import annotations
import sys
import json
import time
from pathlib import Path
import pandas as pd

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from amda.config import load_dataset_config, load_protocol
from amda.data import (
    load_dataset,
    validate_dataset_quality,
    profile_dataset,
    split_dataset,
    LeakageSafePreprocessor,
    DatasetSchema,
)
from amda.models import (
    train_baseline_models,
    tune_models,
    evaluate_classification,
    ModelRegistry,
    ModelPredictor,
)
from amda.integrations import MLflowTracker, DVCTracker


def main():
    print("=" * 70)
    print("AMDA SUPERVISED MACHINE LEARNING LIFECYCLE EXECUTION")
    print("=" * 70)

    start_time = time.time()

    # 1. Load Configurations
    protocol = load_protocol("protocol_v1.yaml")
    ds_config = load_dataset_config("elec2")
    seed = protocol.seeds[0] # Seed 42

    print(f"Protocol: {protocol.name} (v{protocol.version})")
    print(f"Dataset Config: {ds_config.display_name}")
    print(f"Target Column: {ds_config.target_column}")
    print(f"Random Seed: {seed}")

    # 2. Ingest Dataset
    data_path = Path("amda_notebook.ipynb/electricity-normalized.csv")
    print(f"\n[Stage 1] Ingesting dataset from: {data_path}")
    df, content_hash = load_dataset(data_path)
    print(f"  Rows loaded: {len(df):,}")
    print(f"  Columns: {len(df.columns)}")
    print(f"  SHA-256 Content Hash: {content_hash}")

    # 3. Data Quality Validation
    print("\n[Stage 2] Running Data Quality Validation")
    quality_report = validate_dataset_quality(df, target_column=ds_config.target_column)
    print(f"  Quality Status: {'PASSED' if quality_report.is_valid else 'FAILED'}")
    print(f"  Issues found: {len(quality_report.issues)}")
    print(f"  Warnings: {len(quality_report.warnings)}")
    print(f"  Target Distribution: {quality_report.metrics.get('target_distribution')}")
    if not quality_report.is_valid:
        raise ValueError(f"Data quality checks failed: {quality_report.issues}")

    # 4. Statistical Profiling
    print("\n[Stage 3] Profiling Feature Distributions")
    profile = profile_dataset(df, target_column=ds_config.target_column)
    profile_dir = Path("artifacts/profiling")
    profile_dir.mkdir(parents=True, exist_ok=True)
    with open(profile_dir / "elec2_profile.json", "w") as f:
        json.dump(profile.to_dict(), f, indent=2, default=str)
    print(f"  Profile serialized to: {profile_dir / 'elec2_profile.json'}")

    # 5. Leakage-Safe Splitting
    print("\n[Stage 4] Partitioning Data (Train=60%, Val=20%, Test=20%)")
    X_train_df, X_val_df, X_test_df, y_train, y_val, y_test, label_encoder = split_dataset(
        df,
        target_column=ds_config.target_column,
        train_ratio=0.60,
        val_ratio=0.20,
        test_ratio=0.20,
        stratify=True,
        shuffle=True,
        random_state=seed,
    )
    print(f"  Train set: {len(X_train_df):,} samples")
    print(f"  Validation set: {len(X_val_df):,} samples")
    print(f"  Holdout Test set: {len(X_test_df):,} samples")

    # 6. Leakage-Safe Preprocessing Pipeline
    print("\n[Stage 5] Fitting Leakage-Safe Preprocessor (Train partition only)")
    preprocessor = LeakageSafePreprocessor(
        k_features=14,
        pca_components=9,
        random_state=seed,
    )
    X_train_trans = preprocessor.fit_transform(X_train_df, y_train)
    X_val_trans = preprocessor.transform(X_val_df)
    X_test_trans = preprocessor.transform(X_test_df)

    print(f"  Input Features: {len(preprocessor.input_feature_names)}")
    print(f"  Engineered Features: {len(preprocessor.engineered_feature_names)}")
    print(f"  Selected Features: {len(preprocessor.selected_feature_names)}")
    print(f"  Final PCA Features: {X_train_trans.shape[1]}")

    # 7. Model Training & Candidate Generation
    print("\n[Stage 6] Training Supervised Model Pool")
    baseline_results = train_baseline_models(
        X_train_trans,
        y_train,
        X_val_trans,
        y_val,
        seed=seed,
        model_names=["Logistic Regression", "Decision Tree", "Random Forest", "SGD Classifier"],
    )

    print("\n  Baseline Validation Results:")
    for name, res in baseline_results.items():
        m = res.val_metrics.metrics
        print(f"    - {name:<20}: F1={m['macro_f1']:.4f} | Acc={m['accuracy']:.4f} | AUC={m.get('roc_auc', 0.0):.4f}")

    # Select champion on validation F1
    sorted_candidates = sorted(
        baseline_results.items(),
        key=lambda item: item[1].val_metrics.primary_metric_value,
        reverse=True,
    )
    champion_name, champion_result = sorted_candidates[0]
    print(f"\n  Selected Validation Champion: {champion_name} (F1: {champion_result.val_metrics.primary_metric_value:.4f})")

    # 8. Holdout Test Evaluation
    print("\n[Stage 7] Evaluating Champion on Isolated Holdout Test Partition")
    champion_model = champion_result.model
    y_test_pred = champion_model.predict(X_test_trans)
    y_test_proba = None
    if hasattr(champion_model, "predict_proba"):
        y_test_proba = champion_model.predict_proba(X_test_trans)
    elif hasattr(champion_model, "decision_function"):
        y_test_proba = champion_model.decision_function(X_test_trans)

    test_metrics = evaluate_classification(y_test, y_test_pred, y_test_proba, primary_metric="f1")
    tm = test_metrics.metrics
    print(f"  Final Holdout Accuracy : {tm['accuracy']:.4f}")
    print(f"  Final Holdout Precision: {tm['precision']:.4f}")
    print(f"  Final Holdout Recall   : {tm['recall']:.4f}")
    print(f"  Final Holdout Macro-F1 : {tm['macro_f1']:.4f}")
    print(f"  Final Holdout ROC-AUC  : {tm.get('roc_auc', 0.0):.4f}")

    # 9. Model Registry & Packaging
    print("\n[Stage 8] Registering Champion in AMDA Model Registry")
    registry = ModelRegistry(base_storage_dir="artifacts/models")
    registered_champion = registry.register_model(
        model_name="ELEC2_Champion_Classifier",
        model_obj=champion_model,
        preprocessor_obj=preprocessor,
        metrics=test_metrics.to_dict(),
        feature_schema={
            "input_features": preprocessor.input_feature_names,
            "selected_features": preprocessor.selected_feature_names,
            "pca_components": 9,
        },
        task_type="binary_classification",
        status="candidate",
    )
    # Promote to active incumbent
    active_model = registry.promote_to_active(registered_champion.model_id)
    print(f"  Registered Model ID: {active_model.model_id}")
    print(f"  Version: v{active_model.version_number}")
    print(f"  Artifact: {active_model.artifact_path}")
    print(f"  Preprocessor: {active_model.preprocessor_path}")
    print(f"  Status: {active_model.status.upper()}")

    # 10. MLflow and DVC Logging
    print("\n[Stage 9] Logging Run Metadata via MLflow Tracker & DVC")
    mlflow_tracker = MLflowTracker(experiment_name="AMDA_Supervised_Lifecycle")
    run_id = mlflow_tracker.log_run(
        run_name=f"elec2_{champion_name.lower().replace(' ', '_')}_training",
        params={
            "dataset": "elec2",
            "seed": seed,
            "model_type": champion_model.__class__.__name__,
            "k_features": 14,
            "pca_components": 9,
            "train_samples": len(X_train_df),
        },
        metrics=test_metrics.metrics,
        tags={"stage": "initial_training", "status": "promoted_active"},
        artifact_paths={
            "model": active_model.artifact_path,
            "preprocessor": active_model.preprocessor_path,
        },
    )
    print(f"  MLflow Logged Run ID: {run_id}")

    dvc_tracker = DVCTracker(dvc_dir="artifacts/dvc_meta")
    dvc_meta = dvc_tracker.track_file(active_model.artifact_path, stage_name="elec2_champion_model")
    print(f"  DVC SHA-256 Hash: {dvc_meta['sha256']}")

    elapsed = time.time() - start_time
    print(f"\nSupervised ML Lifecycle completed successfully in {elapsed:.2f} seconds.")
    print("=" * 70)


if __name__ == "__main__":
    main()
