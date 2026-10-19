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
    explain_with_groq_tool,
    persist_to_supabase_tool,
    ToolExecutionLog,
)
from ..persistence.repository import AMDARepository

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
) -> Dict[str, Any]:
    """Executes the complete multi-agent pipeline with explicit tool calling."""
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
        step_index=3,
    )
    tool_logs.append(split_log)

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
    )
    tool_logs.append(train_log)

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
        step_index=6,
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
        "tool_execution_logs": [log.to_dict() for log in tool_logs],
    }
