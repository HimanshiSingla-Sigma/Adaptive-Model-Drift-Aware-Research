"""Multi-Agent Autonomous AutoML Pipeline Orchestrator with Explicit Tool Calling."""

from __future__ import annotations
import logging
from typing import Dict, Any, List, Optional
import pandas as pd

from .automl_tools import (
    clean_dataset_tool,
    preprocess_features_tool,
    transform_and_split_tool,
    train_supervised_model_tool,
    tune_hyperparameters_tool,
    explain_with_groq_tool,
    persist_to_supabase_tool,
    ToolExecutionLog,
)
from ..persistence.repository import AMDARepository
from ..services.candidate_evaluation_policy import evaluate_bootstrap_gate
import numpy as np

logger = logging.getLogger("amda.agents.automl_pipeline")


def run_automl_multi_agent_pipeline(
    df: pd.DataFrame,
    dataset_name: str,
    target_column: str,
    model_type: str = "random_forest",
    test_size: float = 0.2,
    seed: int = 42,
    missing_strategy: str = "median",
    scaling: str = "standard",
    user_id: Optional[str] = None,
    project_name: Optional[str] = None,
    project_id: Optional[str] = None,
    reference_source: Optional[Dict[str, Any]] = None,
    tune_hyperparameters: bool = True,
    cv_folds: int = 5,
) -> Dict[str, Any]:
    """Executes the complete multi-agent pipeline with explicit tool calling.

    reference_source describes the exact training data ({"type": "upload", "path", "sha256"} or
    {"type": "sample", "sample_id"}); it becomes the project's monitoring reference.
    """
    tool_logs: List[ToolExecutionLog] = []
    repo = AMDARepository()
    active_project_name = project_name or f"{dataset_name} MLOps Project"

    # Step 1: Data Quality Agent calls clean_dataset_tool
    logger.info("Agent [Data Quality]: Invoking clean_dataset_tool...")
    cleaned_df, clean_log = clean_dataset_tool(
        df=df,
        target_col=target_column,
        missing_strategy=missing_strategy,
        drop_duplicates=True,
        step_index=1,
    )
    tool_logs.append(clean_log)

    # Step 2: Feature Engineering Agent calls preprocess_features_tool
    logger.info("Agent [Feature Engineering]: Invoking preprocess_features_tool...")
    X, y, feature_names, target_classes, prep_log = preprocess_features_tool(
        df=cleaned_df,
        target_col=target_column,
        scaling=scaling,
        step_index=2,
    )
    tool_logs.append(prep_log)

    # Step 3: Transformation Agent calls transform_and_split_tool
    logger.info("Agent [Data Transformation]: Invoking transform_and_split_tool...")
    X_train, y_train, X_val, y_val, X_test, y_test, baseline_profile, split_log = transform_and_split_tool(
        X=X,
        y=y,
        feature_names=feature_names,
        test_size=test_size,
        val_size=0.1,
        seed=seed,
        scaling=scaling,
        missing_strategy=missing_strategy,
        project_name=active_project_name,
        project_id=project_id,
        step_index=3,
    )
    tool_logs.append(split_log)

    # Step 3b: Model Selection Agent tunes hyperparameters with stratified k-fold CV on the training partition only
    # (preprocessing refitted inside each fold); validation and test rows are not used.
    X_train_raw = split_log.details.pop("X_train_raw", None)
    best_params: Dict[str, Any] = {}
    tuning: Dict[str, Any] = {"tuned": False, "reason": "disabled for this run"}
    if tune_hyperparameters and X_train_raw is not None:
        logger.info(f"Agent [Model Selection]: Invoking tune_hyperparameters_tool ({cv_folds}-fold CV)...")
        best_params, tuning, tune_log = tune_hyperparameters_tool(
            X_train_raw=X_train_raw,
            y_train=y_train,
            feature_names=feature_names,
            model_type=model_type,
            seed=seed,
            scaling=scaling,
            missing_strategy=missing_strategy,
            cv_folds=cv_folds,
            step_index=4,
        )
        tool_logs.append(tune_log)

    # Step 4: Model Training Agent calls train_supervised_model_tool
    logger.info(f"Agent [Model Training]: Invoking train_supervised_model_tool with algorithm='{model_type}'...")
    model, metrics, feature_importances, confusion_mat, train_log = train_supervised_model_tool(
        X_train=X_train,
        y_train=y_train,
        X_val=X_val,
        y_val=y_val,
        X_test=X_test,
        y_test=y_test,
        model_type=model_type,
        feature_names=feature_names,
        target_classes=target_classes,
        seed=seed,
        step_index=4,
        project_id=project_id,
        project_name=active_project_name,
        user_id=user_id,
        # MLflow stage is informational; the DB decides champion status after the gate below
        register_as_champion=False,
        hyperparameters=best_params,
    )
    tool_logs.append(train_log)

    # First-champion gate (U10, chance baseline U15): beat chance-level macro-F1 on the holdout with CI_lower > 0
    majority_class = int(np.bincount(np.asarray(y_train).astype(int)).argmax())
    train_prior = np.bincount(np.asarray(y_train).astype(int)) / len(y_train)
    bootstrap_gate = evaluate_bootstrap_gate(y_test, model.predict(X_test), majority_class, class_prior=train_prior)

    # Step 5: Explainability Agent calls explain_with_groq_tool
    logger.info("Agent [Explainability & Synthesis]: Invoking explain_with_groq_tool...")
    summary_md, llm_model_name, is_llm, xai_log = explain_with_groq_tool(
        dataset_name=dataset_name,
        target_col=target_column,
        model_name=train_log.details.get("display_name", model_type),
        metrics=metrics,
        feature_importances=feature_importances,
        cleaning_summary=clean_log.summary,
        preprocessing_summary=prep_log.summary,
        step_index=5,
    )
    tool_logs.append(xai_log)

    # Step 6: Governance & Persistence Agent calls persist_to_supabase_tool
    logger.info("Agent [Governance & Persistence]: Invoking persist_to_supabase_tool...")
    fitted_preprocessor = split_log.details.pop("preprocessor_obj", None)
    train_row_count = int(X_train.shape[0])
    persisted_ids, persist_log = persist_to_supabase_tool(
        repo=repo,
        user_id=user_id,
        project_name=active_project_name,
        dataset_name=dataset_name,
        target_col=target_column,
        model_type=model_type,
        metrics=metrics,
        feature_names=feature_names,
        baseline_profile=baseline_profile,
        summary_markdown=summary_md,
        tool_logs=tool_logs,
        project_id=project_id,
        step_index=6,
        model_obj=model,
        preprocessor_obj=fitted_preprocessor,
        seed=seed,
        sample_count=train_row_count,
        reference_source=reference_source,
        bootstrap_gate=bootstrap_gate,
        holdout={"X_test_raw": split_log.details.get("X_test_raw"), "y_test": y_test},
        source_row_count=int(len(df)),
        target_classes=target_classes,
        feature_importances=feature_importances,
        is_llm_generated=is_llm,
        tuning={"tuned_params": best_params, **{k: v for k, v in tuning.items() if k != "candidates"}},
    )
    tool_logs.append(persist_log)

    # Convert confusion matrix to formatted structure for frontend
    cm_formatted = {
        "labels": target_classes,
        "matrix": confusion_mat,
    }

    return {
        "status": "success",
        "dataset_name": dataset_name,
        "target_column": target_column,
        "model_type": model_type,
        "metrics": metrics,
        "feature_importances": feature_importances,
        "confusion_matrix": cm_formatted,
        "executive_summary_markdown": summary_md,
        "is_llm_generated": is_llm,
        "groq_model": llm_model_name,
        "persisted_ids": persisted_ids,
        "champion_status": persisted_ids.get("champion_status"),
        "bootstrap_gate": persisted_ids.get("bootstrap_gate"),
        "candidate_evaluation": persisted_ids.get("candidate_evaluation"),
        "hyperparameter_tuning": tuning,
        "tool_execution_logs": [log.to_dict() for log in tool_logs],
    }
