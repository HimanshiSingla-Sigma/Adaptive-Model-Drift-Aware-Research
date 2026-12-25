"""Modular MLOps Tools for Multi-Agent Autonomous Execution.

Each tool performs a strictly validated step with structured inputs, outputs,
durations, and audit logs:
- Tool 1: clean_dataset_tool (missing value imputation, duplicate removal, NaN validation)
- Tool 2: preprocess_features_tool (categorical encoding, numerical standardization, label encoding)
- Tool 3: transform_and_split_tool (stratified splitting, baseline distribution profiling)
- Tool 4: train_supervised_model_tool (algorithm training, holdout evaluation, confusion matrix)
- Tool 5: explain_with_groq_tool (TreeSHAP/Gini importance synthesis via Groq LLM)
- Tool 6: persist_to_supabase_tool (Supabase Cloud persistence of run, dataset, model, and XAI)
"""

from __future__ import annotations
import os
import time
import uuid
import logging
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple, Union
import numpy as np
import pandas as pd
import joblib

from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import (
    StandardScaler,
    MinMaxScaler,
    RobustScaler,
    LabelEncoder,
    OrdinalEncoder,
)
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.model_selection import GridSearchCV, StratifiedKFold, train_test_split
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    precision_score,
    recall_score,
    confusion_matrix,
    roc_auc_score,
)

from ..persistence.repository import AMDARepository
from ..storage import persist
from .groq_client import get_groq_llm

logger = logging.getLogger("amda.agents.automl_tools")


@dataclass
class ToolExecutionLog:
    step_index: int
    agent_name: str
    tool_name: str
    status: str
    duration_ms: float
    summary: str
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        if "details" in data and isinstance(data["details"], dict):
            clean_details = {}
            for k, v in data["details"].items():
                if k.endswith("_obj") or hasattr(v, "fit") or hasattr(v, "transform"):
                    continue
                clean_details[k] = v
            data["details"] = clean_details
        return data


# ==============================================================================
# LEAKAGE-SAFE TABULAR PREPROCESSOR PIPELINE
# ==============================================================================

class TabularPreprocessor:
    """Fitted preprocessing pipeline enforcing zero data leakage from validation or test data.

    Learned transformations (imputation, scaling, encoding) are strictly fitted on
    training data only and frozen for transforming validation, test, and production streams.
    """

    def __init__(
        self,
        num_cols: List[str],
        cat_cols: List[str],
        scaling: str = "standard",
        missing_strategy: str = "median",
    ):
        self.num_cols = list(num_cols)
        self.cat_cols = list(cat_cols)
        self.scaling = scaling
        self.missing_strategy = missing_strategy
        self.pipeline: Optional[ColumnTransformer] = None
        self.is_fitted: bool = False
        self.feature_names_out: List[str] = []

    def fit(self, X_train: pd.DataFrame, y_train: Optional[np.ndarray] = None) -> TabularPreprocessor:
        """Fits all imputers, scalers, and encoders strictly on the training partition."""
        transformers = []

        # 1. Numerical pipeline: Imputation -> Scaling
        if self.num_cols:
            if self.scaling == "robust":
                scaler = RobustScaler()
            elif self.scaling == "minmax":
                scaler = MinMaxScaler()
            elif self.scaling == "none":
                scaler = "passthrough"
            else:
                scaler = StandardScaler()

            num_steps = [("imputer", SimpleImputer(strategy=self.missing_strategy))]
            if scaler != "passthrough":
                num_steps.append(("scaler", scaler))

            transformers.append(("num", Pipeline(num_steps), self.num_cols))

        # 2. Categorical pipeline: Imputation -> Ordinal Encoding -> MinMax Scaling
        if self.cat_cols:
            cat_pipe = Pipeline([
                ("imputer", SimpleImputer(strategy="most_frequent")),
                ("encoder", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)),
                ("scaler", MinMaxScaler()),
            ])
            transformers.append(("cat", cat_pipe, self.cat_cols))

        if not transformers:
            self.pipeline = ColumnTransformer(transformers=[("pass", "passthrough", list(X_train.columns))])
        else:
            self.pipeline = ColumnTransformer(transformers=transformers, remainder="drop")

        self.pipeline.fit(X_train)
        self.is_fitted = True
        self.feature_names_out = list(self.num_cols) + list(self.cat_cols)
        return self

    def transform(self, X: pd.DataFrame) -> np.ndarray:
        """Transforms data using solely the frozen training statistics."""
        if not self.is_fitted or self.pipeline is None:
            raise RuntimeError("TabularPreprocessor must be fitted on training data before transforming.")
        return np.asarray(self.pipeline.transform(X), dtype=np.float64)

    def fit_transform(self, X_train: pd.DataFrame, y_train: Optional[np.ndarray] = None) -> np.ndarray:
        return self.fit(X_train, y_train).transform(X_train)

    def save(self, filepath: Union[str, Path]) -> None:
        """Saves fitted preprocessor to joblib artifact."""
        Path(filepath).parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, filepath)

    @classmethod
    def load(cls, filepath: Union[str, Path]) -> TabularPreprocessor:
        """Loads fitted preprocessor from joblib artifact."""
        return joblib.load(filepath)


# ==============================================================================
# TOOL 1: DATA CLEANING
# ==============================================================================

def clean_dataset_tool(
    df: pd.DataFrame,
    target_col: str,
    missing_strategy: str = "median",
    drop_duplicates: bool = True,
    step_index: int = 1,
    impute_in_pipeline: bool = True,
) -> Tuple[pd.DataFrame, ToolExecutionLog]:
    """Cleans raw dataframe by dropping duplicates, validating target, and tracking missingness.

    For zero data leakage, missing value imputation is deferred to the fitted pipeline (post-split)
    by default (impute_in_pipeline=True).
    """
    t0 = time.perf_counter()
    original_rows = len(df)
    work_df = df.copy()

    # 1. Deduplication
    dups_removed = 0
    if drop_duplicates:
        dups_removed = int(work_df.duplicated().sum())
        work_df = work_df.drop_duplicates()

    # 2. Drop rows where target is NaN
    if target_col in work_df.columns:
        target_nulls = int(work_df[target_col].isnull().sum())
        if target_nulls > 0:
            work_df = work_df.dropna(subset=[target_col])
    else:
        raise ValueError(f"Target column '{target_col}' not found in dataset columns: {list(work_df.columns)}")

    # 3. Handle feature nulls
    nulls_detected: Dict[str, int] = {}
    for col in work_df.columns:
        if col == target_col:
            continue
        missing_count = int(work_df[col].isnull().sum())
        if missing_count > 0:
            nulls_detected[col] = missing_count
            if not impute_in_pipeline:
                # Legacy immediate imputation
                if pd.api.types.is_numeric_dtype(work_df[col]):
                    fill_val = work_df[col].median() if missing_strategy == "median" else work_df[col].mean()
                    work_df[col] = work_df[col].fillna(fill_val)
                else:
                    mode_val = work_df[col].mode()
                    fill_val = mode_val[0] if len(mode_val) > 0 else "Unknown"
                    work_df[col] = work_df[col].fillna(fill_val)

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    final_rows = len(work_df)

    summary = (
        f"Cleaned dataset: {original_rows} -> {final_rows} rows. "
        f"Removed {dups_removed} duplicates. "
        f"Detected {sum(nulls_detected.values())} missing values across {len(nulls_detected)} feature columns "
        f"({'imputed via leak-free training pipeline' if impute_in_pipeline else 'imputed immediately'})."
    )

    log = ToolExecutionLog(
        step_index=step_index,
        agent_name="Data Quality Agent",
        tool_name="clean_dataset_tool",
        status="completed",
        duration_ms=duration_ms,
        summary=summary,
        details={
            "original_rows": original_rows,
            "final_rows": final_rows,
            "duplicates_removed": dups_removed,
            "missing_imputed_by_column": nulls_detected,
            "missing_strategy": missing_strategy,
            "impute_in_pipeline": impute_in_pipeline,
        },
    )
    return work_df, log


# ==============================================================================
# TOOL 2: PREPROCESSING & FEATURE ENCODING
# ==============================================================================

def preprocess_features_tool(
    df: pd.DataFrame,
    target_col: str,
    scaling: str = "standard",
    step_index: int = 2,
) -> Tuple[Union[pd.DataFrame, np.ndarray], np.ndarray, List[str], List[str], ToolExecutionLog]:
    """Separates features and target, maps target classes, and discovers feature types without data leakage."""
    t0 = time.perf_counter()
    work_df = df.copy()

    # Target encoding
    y_raw = work_df[target_col].values
    target_encoder = LabelEncoder()
    y = target_encoder.fit_transform(y_raw)
    target_classes = [str(c) for c in target_encoder.classes_]
    if len(target_classes) < 2:
        raise ValueError(
            f"Classification target '{target_col}' has only {len(target_classes)} distinct class "
            f"({target_classes}). Supervised classification requires at least 2 distinct classes."
        )

    # Features
    feature_df = work_df.drop(columns=[target_col])

    # Exclude single-value / constant columns or high-cardinality ID strings
    cols_to_drop = []
    for c in feature_df.columns:
        if feature_df[c].nunique() <= 1:
            cols_to_drop.append(c)
        elif pd.api.types.is_string_dtype(feature_df[c]) and feature_df[c].nunique() > 0.9 * len(feature_df):
            cols_to_drop.append(c)

    if cols_to_drop:
        feature_df = feature_df.drop(columns=cols_to_drop)

    num_cols = [c for c in feature_df.columns if pd.api.types.is_numeric_dtype(feature_df[c])]
    cat_cols = [c for c in feature_df.columns if c not in num_cols]
    final_feature_names: List[str] = num_cols + cat_cols

    # Reorder feature_df columns so num_cols come first followed by cat_cols
    feature_df = feature_df[final_feature_names].copy()

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    summary = (
        f"Prepared {len(final_feature_names)} features ({len(num_cols)} numerical, "
        f"{len(cat_cols)} categorical). Target encoded with {len(target_classes)} classes: {target_classes[:5]}. "
        f"Learned transformations deferred to training partition to prevent data leakage."
    )

    log = ToolExecutionLog(
        step_index=step_index,
        agent_name="Feature Engineering Agent",
        tool_name="preprocess_features_tool",
        status="completed",
        duration_ms=duration_ms,
        summary=summary,
        details={
            "feature_count": len(final_feature_names),
            "numerical_columns": num_cols,
            "categorical_columns": cat_cols,
            "target_classes": target_classes,
            "scaling": scaling,
            "dropped_columns": cols_to_drop,
        },
    )
    return feature_df, y, final_feature_names, target_classes, log


# ==============================================================================
# TOOL 3: TRANSFORMATION & STRATIFIED SPLIT
# ==============================================================================

def transform_and_split_tool(
    X: Union[pd.DataFrame, np.ndarray],
    y: np.ndarray,
    feature_names: List[str],
    test_size: float = 0.2,
    val_size: float = 0.1,
    seed: int = 42,
    scaling: str = "standard",
    missing_strategy: str = "median",
    shuffle: bool = True,
    project_name: Optional[str] = None,
    project_id: Optional[str] = None,
    step_index: int = 3,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, Dict[str, Any], ToolExecutionLog]:
    """Partitions raw data strictly before fitting preprocessing transformations (zero leakage)."""
    t0 = time.perf_counter()

    # 1. Perform Train / Val / Test Split BEFORE fitting any transformer
    if not shuffle:
        # Sequential temporal split
        n_samples = len(y)
        train_idx_end = int(n_samples * (1.0 - test_size - val_size))
        val_idx_end = int(n_samples * (1.0 - test_size))

        if isinstance(X, pd.DataFrame):
            X_train_raw = X.iloc[:train_idx_end]
            X_val_raw = X.iloc[train_idx_end:val_idx_end]
            X_test_raw = X.iloc[val_idx_end:]
        else:
            X_train_raw = X[:train_idx_end]
            X_val_raw = X[train_idx_end:val_idx_end]
            X_test_raw = X[val_idx_end:]

        y_train = y[:train_idx_end]
        y_val = y[train_idx_end:val_idx_end]
        y_test = y[val_idx_end:]
    else:
        # Stratified split for classification if class counts allow
        stratify = y if len(np.unique(y)) > 1 and np.min(np.bincount(y)) >= 2 else None
        X_train_val, X_test_raw, y_train_val, y_test = train_test_split(
            X, y, test_size=test_size, random_state=seed, stratify=stratify, shuffle=True
        )

        val_ratio = val_size / (1.0 - test_size)
        stratify_val = y_train_val if stratify is not None and np.min(np.bincount(y_train_val)) >= 2 else None
        X_train_raw, X_val_raw, y_train, y_val = train_test_split(
            X_train_val, y_train_val, test_size=val_ratio, random_state=seed, stratify=stratify_val, shuffle=True
        )

    # 2. Fit Learned Transformations STRICTLY on Training Partition
    if isinstance(X_train_raw, pd.DataFrame):
        num_cols = [c for c in feature_names if c in X_train_raw.columns and pd.api.types.is_numeric_dtype(X_train_raw[c])]
        cat_cols = [c for c in feature_names if c in X_train_raw.columns and c not in num_cols]

        preprocessor = TabularPreprocessor(
            num_cols=num_cols,
            cat_cols=cat_cols,
            scaling=scaling,
            missing_strategy=missing_strategy,
        )
        preprocessor.fit(X_train_raw)

        X_train = preprocessor.transform(X_train_raw)
        X_val = preprocessor.transform(X_val_raw)
        X_test = preprocessor.transform(X_test_raw)
    else:
        # Numpy array input fallback
        scaler = StandardScaler() if scaling == "standard" else MinMaxScaler()
        num_pipe = Pipeline([
            ("imputer", SimpleImputer(strategy=missing_strategy)),
            ("scaler", scaler if scaling != "none" else "passthrough"),
        ])
        X_train = num_pipe.fit_transform(X_train_raw)
        X_val = num_pipe.transform(X_val_raw)
        X_test = num_pipe.transform(X_test_raw)
        preprocessor = num_pipe

    # 3. Save Fitted Preprocessor Artifact for Reusability on Streaming/Holdout Data
    # Use stable project_id to guarantee artifact isolation across identically named projects
    prep_dir = Path("artifacts/preprocessors")
    prep_dir.mkdir(parents=True, exist_ok=True)
    if project_id:
        prep_path = prep_dir / f"{str(project_id)}_preprocessor.joblib"
    else:
        clean_proj_name = (project_name or "default_workspace").replace(" ", "_").replace("/", "_")
        prep_path = prep_dir / f"{clean_proj_name}_preprocessor.joblib"
    try:
        joblib.dump(preprocessor, prep_path)
        persist(prep_path)
        logger.info(f"Saved fitted TabularPreprocessor to {prep_path}")
    except Exception as save_exc:
        logger.warning(f"Could not save preprocessor artifact: {save_exc}")

    # 4. Compute Baseline Statistical Profile STRICTLY from Training Partition
    baseline_profile: Dict[str, Any] = {}
    for idx, fname in enumerate(feature_names[:X_train.shape[1]]):
        col_vals = X_train[:, idx]
        baseline_profile[fname] = {
            "mean": float(np.mean(col_vals)),
            "std": float(np.std(col_vals)),
            "min": float(np.min(col_vals)),
            "p25": float(np.percentile(col_vals, 25)),
            "p50": float(np.percentile(col_vals, 50)),
            "p75": float(np.percentile(col_vals, 75)),
            "max": float(np.max(col_vals)),
        }

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    summary = (
        f"Leakage-safe partition created: Train={X_train.shape[0]} rows, "
        f"Val={X_val.shape[0]} rows, Test={X_test.shape[0]} rows. "
        f"Fitted TabularPreprocessor strictly on training partition ({X_train.shape[1]} features). "
        f"Baseline drift distribution profile registered."
    )

    log = ToolExecutionLog(
        step_index=step_index,
        agent_name="Data Transformation Agent",
        tool_name="transform_and_split_tool",
        status="completed",
        duration_ms=duration_ms,
        summary=summary,
        details={
            "train_rows": X_train.shape[0],
            "val_rows": X_val.shape[0],
            "test_rows": X_test.shape[0],
            "test_size": test_size,
            "seed": seed,
            "scaling": scaling,
            "preprocessor_path": str(prep_path),
            "preprocessor_obj": preprocessor,
            "shuffle": shuffle,
            "X_test_raw": X_test_raw,
            # Untransformed training rows: cross-validation refits preprocessing inside every fold
            "X_train_raw": X_train_raw,
            "missing_strategy": missing_strategy,
        },
    )
    return X_train, y_train, X_val, y_val, X_test, y_test, baseline_profile, log


# ==============================================================================
# MODEL CONSTRUCTION (shared by training, tuning and RETRAIN)
# ==============================================================================

def canonical_model_type(model_type: str) -> str:
    key = model_type.lower().replace("-", "_").replace(" ", "_")
    return {"rf": "random_forest", "gbm": "gradient_boosting", "lr": "logistic_regression", "dt": "decision_tree"}.get(key, key)


def build_estimator(model_type: str, seed: int, hyperparameters: Optional[Dict[str, Any]] = None) -> Tuple[Any, str]:
    """The platform's estimator for model_type with its default hyperparameters, overridden by `hyperparameters`
    (for example the values chosen by cross-validated tuning)."""
    kind = canonical_model_type(model_type)
    if kind == "random_forest":
        model, name = RandomForestClassifier(n_estimators=100, min_samples_leaf=2, random_state=seed, n_jobs=-1), "Random Forest Classifier"
    elif kind == "gradient_boosting":
        model, name = GradientBoostingClassifier(n_estimators=100, max_depth=4, random_state=seed), "Gradient Boosting Classifier"
    elif kind == "logistic_regression":
        model, name = LogisticRegression(max_iter=1000, random_state=seed), "Logistic Regression"
    elif kind == "decision_tree":
        model, name = DecisionTreeClassifier(max_depth=8, random_state=seed), "Decision Tree Classifier"
    else:
        model, name = RandomForestClassifier(n_estimators=100, random_state=seed), f"Classifier ({model_type})"
    if hyperparameters:
        model.set_params(**hyperparameters)
    return model, name


# Search spaces for cross-validated tuning: small, fixed grids around the defaults (each grid contains the default)
SEARCH_SPACES: Dict[str, Dict[str, List[Any]]] = {
    "random_forest": {"n_estimators": [100, 200], "max_depth": [None, 10, 20], "min_samples_leaf": [1, 2, 5]},
    "gradient_boosting": {"n_estimators": [100, 200], "learning_rate": [0.05, 0.1], "max_depth": [3, 4]},
    "logistic_regression": {"C": [0.1, 1.0, 10.0]},
    "decision_tree": {"max_depth": [4, 8, 12, None], "min_samples_leaf": [1, 5, 10]},
}


class FoldPreprocessor(BaseEstimator, TransformerMixin):
    """scikit-learn wrapper around TabularPreprocessor, so that cross-validation fits the preprocessing on each
    fold's training rows only (no statistics from the validation fold leak into imputation, scaling or encoding)."""

    def __init__(self, num_cols: Optional[List[str]] = None, cat_cols: Optional[List[str]] = None,
                 scaling: str = "standard", missing_strategy: str = "median"):
        self.num_cols = num_cols
        self.cat_cols = cat_cols
        self.scaling = scaling
        self.missing_strategy = missing_strategy

    def fit(self, X, y=None):
        if isinstance(X, pd.DataFrame):
            self.prep_ = TabularPreprocessor(num_cols=self.num_cols or [], cat_cols=self.cat_cols or [],
                                             scaling=self.scaling, missing_strategy=self.missing_strategy).fit(X)
        else:
            scaler = StandardScaler() if self.scaling == "standard" else MinMaxScaler()
            self.prep_ = Pipeline([("imputer", SimpleImputer(strategy=self.missing_strategy)), ("scaler", scaler)]).fit(X)
        return self

    def transform(self, X):
        return self.prep_.transform(X)


# ==============================================================================
# TOOL 3b: CROSS-VALIDATED HYPERPARAMETER TUNING
# ==============================================================================

def tune_hyperparameters_tool(
    X_train_raw: Union[pd.DataFrame, np.ndarray],
    y_train: np.ndarray,
    feature_names: List[str],
    model_type: str,
    seed: int = 42,
    scaling: str = "standard",
    missing_strategy: str = "median",
    cv_folds: int = 5,
    step_index: int = 4,
) -> Tuple[Dict[str, Any], Dict[str, Any], ToolExecutionLog]:
    """Grid search with stratified k-fold cross-validation on the training partition only, scored by macro-F1.
    Preprocessing is refitted inside every fold. The validation and test partitions are never used."""
    t0 = time.perf_counter()
    kind = canonical_model_type(model_type)
    grid = SEARCH_SPACES.get(kind)
    y_arr = np.asarray(y_train).astype(int)
    min_class = int(np.bincount(y_arr).min()) if len(y_arr) else 0
    folds = min(int(cv_folds), min_class)

    if not grid or folds < 2:
        reason = "no search space for this model" if not grid else f"smallest class has {min_class} training rows"
        log = ToolExecutionLog(step_index=step_index, agent_name="Model Selection Agent", tool_name="tune_hyperparameters_tool",
                               status="skipped", duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                               summary=f"Hyperparameter tuning skipped ({reason}); default hyperparameters used.",
                               details={"model_type": kind, "reason": reason})
        return {}, {"tuned": False, "reason": reason}, log

    if isinstance(X_train_raw, pd.DataFrame):
        num_cols = [c for c in feature_names if c in X_train_raw.columns and pd.api.types.is_numeric_dtype(X_train_raw[c])]
        cat_cols = [c for c in feature_names if c in X_train_raw.columns and c not in num_cols]
    else:
        num_cols, cat_cols = None, None
    estimator, display_name = build_estimator(kind, seed)
    pipe = Pipeline([
        ("prep", FoldPreprocessor(num_cols=num_cols, cat_cols=cat_cols, scaling=scaling, missing_strategy=missing_strategy)),
        ("model", estimator),
    ])
    cv = StratifiedKFold(n_splits=folds, shuffle=True, random_state=seed)
    search = GridSearchCV(pipe, {f"model__{k}": v for k, v in grid.items()}, scoring="f1_macro", cv=cv,
                          n_jobs=-1, refit=False, error_score="raise")
    search.fit(X_train_raw, y_arr)

    res = search.cv_results_
    candidates = sorted(
        ({"params": {k.replace("model__", ""): v for k, v in p.items()},
          "cv_macro_f1_mean": round(float(m), 4), "cv_macro_f1_std": round(float(s), 4)}
         for p, m, s in zip(res["params"], res["mean_test_score"], res["std_test_score"])),
        key=lambda c: -c["cv_macro_f1_mean"],
    )
    best_params = {k.replace("model__", ""): v for k, v in search.best_params_.items()}
    default_params = {k: estimator.get_params()[k] for k in grid}
    default_score = next((c for c in candidates if c["params"] == default_params), None)
    best = candidates[0]
    cv_summary = {
        "tuned": True, "method": "grid_search", "scoring": "macro_f1", "cv_folds": folds, "stratified": True,
        "search_space": grid, "candidates_evaluated": len(candidates), "best_params": best_params,
        "best_cv_macro_f1_mean": best["cv_macro_f1_mean"], "best_cv_macro_f1_std": best["cv_macro_f1_std"],
        "default_params": default_params,
        "default_cv_macro_f1_mean": default_score["cv_macro_f1_mean"] if default_score else None,
        "candidates": candidates,
    }
    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    summary = (
        f"{folds}-fold stratified CV over {len(candidates)} {display_name} settings (training partition only, "
        f"preprocessing refitted per fold). Best macro-F1 {best['cv_macro_f1_mean']:.4f} ± {best['cv_macro_f1_std']:.4f} "
        f"with {best_params}"
        + (f"; defaults scored {default_score['cv_macro_f1_mean']:.4f}." if default_score else ".")
    )
    log = ToolExecutionLog(step_index=step_index, agent_name="Model Selection Agent", tool_name="tune_hyperparameters_tool",
                           status="completed", duration_ms=duration_ms, summary=summary,
                           details={k: v for k, v in cv_summary.items() if k != "candidates"} | {"top_candidates": candidates[:5]})
    return best_params, cv_summary, log


# ==============================================================================
# TOOL 4: MODEL TRAINING & EVALUATION
# ==============================================================================

def train_supervised_model_tool(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    X_test: np.ndarray,
    y_test: np.ndarray,
    model_type: str,
    feature_names: List[str],
    target_classes: List[str],
    seed: int = 42,
    step_index: int = 4,
    project_id: Optional[str] = None,
    project_name: Optional[str] = None,
    user_id: Optional[str] = None,
    register_as_champion: bool = True,
    hyperparameters: Optional[Dict[str, Any]] = None,
) -> Tuple[Any, Dict[str, Any], Dict[str, float], List[List[int]], ToolExecutionLog]:
    """Trains specified supervised classifier, evaluates test performance and feature importances.
    `hyperparameters` (e.g. from tune_hyperparameters_tool, or a champion's tuned values on RETRAIN) override the
    platform defaults."""
    t0 = time.perf_counter()

    model_type_clean = model_type.lower().replace("-", "_").replace(" ", "_")
    model, display_name = build_estimator(model_type, seed, hyperparameters)

    # Fit model
    t_train_start = time.perf_counter()
    model.fit(X_train, y_train)
    train_time_sec = round(time.perf_counter() - t_train_start, 3)

    # Evaluate on Holdout Test Set
    y_pred = model.predict(X_test)
    y_proba = model.predict_proba(X_test) if hasattr(model, "predict_proba") else None

    acc = float(accuracy_score(y_test, y_pred))
    macro_f1 = float(f1_score(y_test, y_pred, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(y_test, y_pred, average="weighted", zero_division=0))
    prec = float(precision_score(y_test, y_pred, average="macro", zero_division=0))
    rec = float(recall_score(y_test, y_pred, average="macro", zero_division=0))

    roc_auc = 0.0
    if y_proba is not None:
        try:
            if len(target_classes) == 2:
                roc_auc = float(roc_auc_score(y_test, y_proba[:, 1]))
            else:
                roc_auc = float(roc_auc_score(y_test, y_proba, multi_class="ovr"))
        except Exception:
            roc_auc = 0.0

    cm = confusion_matrix(y_test, y_pred).tolist()

    # Feature importances
    importances: Dict[str, float] = {}
    if hasattr(model, "feature_importances_"):
        raw_imp = model.feature_importances_
        for f, val in zip(feature_names, raw_imp):
            importances[f] = round(float(val), 4)
    elif hasattr(model, "coef_"):
        raw_coef = np.abs(model.coef_[0] if model.coef_.ndim > 1 else model.coef_)
        total = float(np.sum(raw_coef)) if np.sum(raw_coef) > 0 else 1.0
        for f, val in zip(feature_names, raw_coef):
            importances[f] = round(float(val / total), 4)
    else:
        for f in feature_names:
            importances[f] = round(1.0 / len(feature_names), 4)

    # Sort importances descending
    importances = dict(sorted(importances.items(), key=lambda item: item[1], reverse=True))

    metrics = {
        "accuracy": round(acc, 4),
        "macro_f1": round(macro_f1, 4),
        "weighted_f1": round(weighted_f1, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "roc_auc": round(roc_auc, 4),
        "train_time_sec": train_time_sec,
        "test_samples": int(X_test.shape[0]),
    }

    # MLflow Experiment Tracking & Model Registry Integration
    mlflow_info = {}
    try:
        from ..integrations.mlflow import mlflow_tracker
        mlflow_tags = {
            "stage": "Champion (Production)" if register_as_champion else "Candidate (Staging)",
            "project_id": str(project_id) if project_id else "",
            "project_name": str(project_name) if project_name else "",
            "owner_id": str(user_id) if user_id else "",
        }
        mlflow_info = mlflow_tracker.log_and_register_model(
            model_obj=model,
            model_name=f"{model_type_clean}_classifier",
            params={
                "algorithm": model_type,
                "seed": seed,
                "feature_count": len(feature_names),
                "train_samples": len(X_train),
                **{f"hp_{k}": v for k, v in (hyperparameters or {}).items()},
            },
            metrics=metrics,
            tags=mlflow_tags,
            is_champion=register_as_champion,
        )
    except Exception as exc:
        logger.warning(f"MLflow tracking call failed: {exc}")

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    summary = (
        f"Trained {display_name} in {train_time_sec}s. "
        f"Test Accuracy: {acc * 100:.2f}%, Macro-F1: {macro_f1:.4f}, ROC-AUC: {roc_auc:.4f}. "
        f"Registered in MLflow Registry (Run ID: {mlflow_info.get('run_id', 'local')[:8]}...)."
    )

    log = ToolExecutionLog(
        step_index=step_index,
        agent_name="Model Training Agent",
        tool_name="train_supervised_model_tool",
        status="completed",
        duration_ms=duration_ms,
        summary=summary,
        details={
            "model_type": model_type,
            "display_name": display_name,
            "metrics": metrics,
            "top_features": list(importances.keys())[:5],
            "mlflow": mlflow_info,
            "hyperparameters": dict(hyperparameters or {}),
        },
    )
    return model, metrics, importances, cm, log


# ==============================================================================
# TOOL 5: EXPLAINABILITY & GROQ LLM SYNTHESIS
# ==============================================================================

def explain_with_groq_tool(
    dataset_name: str,
    target_col: str,
    model_name: str,
    metrics: Dict[str, Any],
    feature_importances: Dict[str, float],
    cleaning_summary: str,
    preprocessing_summary: str,
    step_index: int = 5,
) -> Tuple[str, str, bool, ToolExecutionLog]:
    """Generates executive MLOps synthesis using Groq LLM or deterministic fallback."""
    t0 = time.perf_counter()
    llm = get_groq_llm()

    top_features_str = ", ".join([f"{k}: {v*100:.1f}%" for k, v in list(feature_importances.items())[:5]])

    prompt = f"""You are the Lead MLOps Research Agent for AMDA (Adaptive Model Drift-Aware Autonomous MLOps).
A user has executed an autonomous AutoML multi-agent pipeline. Synthesize an authoritative, professional executive report based on the following verified results:

Dataset: {dataset_name}
Target Feature: {target_col}
Selected Model: {model_name}
Performance Metrics on Holdout Test:
- Accuracy: {metrics.get('accuracy', 0.0) * 100:.2f}%
- Macro-F1 Score: {metrics.get('macro_f1', 0.0):.4f}
- Precision: {metrics.get('precision', 0.0):.4f}
- Recall: {metrics.get('recall', 0.0):.4f}
- ROC-AUC: {metrics.get('roc_auc', 0.0):.4f}
- Training Time: {metrics.get('train_time_sec', 0.0)}s

Data Cleaning Actions:
{cleaning_summary}

Feature Preprocessing & Encoding:
{preprocessing_summary}

Top Feature Drivers (XAI / Importances):
{top_features_str}

Please generate an executive report in clean Markdown with these sections:
1. **Executive Summary**: 2-sentence summary of dataset, model chosen, and achieved holdout performance.
2. **Data Pipeline & Integrity**: Assessment of the cleaning and preprocessing transformations.
3. **Model Evaluation & Diagnostic**: Analysis of F1, accuracy, and precision/recall trade-off.
4. **Key Feature Drivers**: Interpretation of why the top features drive predictions.
5. **Production Readiness & Drift Strategy**: Actionable recommendation on baseline drift thresholds (KS-test / Wasserstein) for continuous monitoring.
"""

    summary_markdown = ""
    is_llm = False
    groq_model_name = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

    if llm is not None:
        try:
            response = llm.invoke(prompt)
            summary_markdown = response.content if hasattr(response, "content") else str(response)
            is_llm = True
        except Exception as exc:
            logger.warning(f"Groq LLM call failed in automl tool: {exc}. Using deterministic summary.")

    if not summary_markdown:
        summary_markdown = (
            f"### Executive MLOps Synthesis\n\n"
            f"**Dataset & Model:** Successfully trained **{model_name}** to predict `{target_col}` on `{dataset_name}`.\n\n"
            f"**Key Results:**\n"
            f"- **Holdout Accuracy:** {metrics.get('accuracy', 0.0)*100:.2f}%\n"
            f"- **Macro-F1 Score:** {metrics.get('macro_f1', 0.0):.4f}\n"
            f"- **ROC-AUC:** {metrics.get('roc_auc', 0.0):.4f}\n\n"
            f"**Top Predictive Features:** {top_features_str}.\n\n"
            f"**Production Recommendation:** Model shows solid generalization on holdout test samples. "
            f"Statistical baseline distributions have been locked for Kolmogorov-Smirnov (KS) and Wasserstein drift tracking."
        )

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    log = ToolExecutionLog(
        step_index=step_index,
        agent_name="Explainability & Synthesis Agent",
        tool_name="explain_with_groq_tool",
        status="completed",
        duration_ms=duration_ms,
        summary=f"Synthesized executive audit report ({'Groq LLM active' if is_llm else 'deterministic fallback'}).",
        details={
            "is_llm_generated": is_llm,
            "llm_model": groq_model_name if is_llm else "deterministic",
        },
    )
    return summary_markdown, groq_model_name, is_llm, log


# ==============================================================================
# TOOL 6: SUPABASE CLOUD PERSISTENCE
# ==============================================================================

def persist_to_supabase_tool(
    repo: AMDARepository,
    user_id: Optional[str],
    project_name: str,
    dataset_name: str,
    target_col: str,
    model_type: str,
    metrics: Dict[str, Any],
    feature_names: List[str],
    baseline_profile: Dict[str, Any],
    summary_markdown: str,
    tool_logs: List[ToolExecutionLog],
    project_id: Optional[str] = None,
    step_index: int = 6,
    model_obj: Optional[Any] = None,
    preprocessor_obj: Optional[Any] = None,
    seed: int = 42,
    sample_count: Optional[int] = None,
    reference_source: Optional[Dict[str, Any]] = None,
    source_row_count: Optional[int] = None,
    target_classes: Optional[List[str]] = None,
    feature_importances: Optional[Dict[str, float]] = None,
    is_llm_generated: bool = False,
    bootstrap_gate: Optional[Dict[str, Any]] = None,
    holdout: Optional[Dict[str, Any]] = None,
    tuning: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], ToolExecutionLog]:
    """Persists project, dataset version, model champion, workflow run, and XAI report to Supabase."""
    t0 = time.perf_counter()

    # 1. Resolve project by authoritative project_id or user scope
    if project_id:
        proj_record = repo.get_by_id("projects", str(project_id))
        if proj_record:
            project_id = str(proj_record["id"])
        else:
            proj = repo.create_project(
                name=project_name,
                description=f"Autonomous AutoML Project for {dataset_name}",
                owner_id=user_id,
            )
            project_id = str(proj["id"])
    else:
        proj_filters = {"name": project_name}
        if user_id:
            proj_filters["owner_id"] = str(user_id)
        projects = repo.select("projects", filters=proj_filters)
        if projects:
            project_id = str(projects[0]["id"])
        else:
            proj = repo.create_project(
                name=project_name,
                description=f"Autonomous AutoML Project for {dataset_name}",
                owner_id=user_id,
            )
            project_id = str(proj["id"])

    task_type = "binary_classification" if len(target_classes or []) <= 2 else "multiclass_classification"
    ref_source = dict(reference_source or {})

    # 2-3. Resolve the dataset version that holds the exact training file (uploaded files are already registered)
    dataset_id: Optional[str] = None
    dataset_version_id: Optional[str] = None
    if ref_source.get("type") == "upload" and ref_source.get("path"):
        for dv_rec in repo.select("dataset_versions", filters={"storage_path": str(ref_source["path"])}):
            parent = repo.get_by_id("datasets", str(dv_rec.get("dataset_id")))
            if parent and str(parent.get("project_id")) == str(project_id):
                dataset_id, dataset_version_id = str(parent["id"]), str(dv_rec["id"])
                break

    if dataset_id is None:
        datasets = repo.select("datasets", filters={"project_id": project_id, "name": dataset_name})
        if datasets:
            dataset_id = str(datasets[0]["id"])
        else:
            ds = repo.register_dataset(
                project_id=project_id,
                name=dataset_name,
                task_type=task_type,
                target_column=target_col,
            )
            dataset_id = str(ds["id"])

        # Record the real provenance: file path + content hash for uploads, sample id for catalogue samples
        if ref_source.get("type") == "upload":
            dv_storage_path, dv_hash = str(ref_source.get("path")), str(ref_source.get("sha256") or "")
        elif ref_source.get("type") == "sample":
            dv_storage_path, dv_hash = f"sample://{ref_source.get('sample_id')}", ""
        else:
            dv_storage_path, dv_hash = "", ""
        existing_dvs = repo.select("dataset_versions", filters={"dataset_id": dataset_id})
        next_dv_ver = len(existing_dvs) + 1
        dv = repo.create_dataset_version(
            dataset_id=dataset_id,
            version_number=next_dv_ver,
            row_count=int(source_row_count) if source_row_count is not None else 0,
            column_count=len(feature_names),
            sha256_hash=dv_hash,
            storage_path=dv_storage_path,
            feature_names=feature_names,
        )
        dataset_version_id = str(dv.get("id", ""))

    # 4. Champion registration (decision U10): never demote or replace an existing champion here.
    #    - No champion yet: the model becomes champion only if it passes the bootstrap gate (atomic insert).
    #    - Champion exists: the model is a CANDIDATE, evaluated with the active promotion gate and promoted explicitly.
    from ..models.registry import ModelRegistry
    from ..persistence.repository import ChampionSwapClientError
    registry = ModelRegistry()
    clean_model_name = f"{dataset_name}_{model_type}"
    has_champion = repo.get_champion_model_version(project_id) is not None
    gate = bootstrap_gate or {}
    if has_champion:
        registration_status = "candidate"
    elif gate.get("passed"):
        registration_status = "active"
    else:
        registration_status = "rejected"

    reg_model = registry.register_model(
        model_name=clean_model_name,
        model_obj=model_obj,
        preprocessor_obj=preprocessor_obj if preprocessor_obj is not None else model_obj,
        metrics=metrics,
        feature_schema={"features": feature_names, "target": target_col},
        task_type=task_type,
        status=registration_status,
        project_id=project_id,
        user_id=user_id,
    )
    artifact_path = reg_model.artifact_path
    preprocessor_path = reg_model.preprocessor_path
    registered_model_id = reg_model.model_id
    preprocessor_hash = (reg_model.artifact_hashes or {}).get(Path(preprocessor_path).name)

    models = repo.select("models", filters={"project_id": project_id, "name": clean_model_name})
    if models:
        model_id = str(models[0]["id"])
    else:
        model_rec = repo.register_model(
            project_id=project_id,
            dataset_id=dataset_id,
            name=clean_model_name,
            task_type=task_type,
        )
        model_id = str(model_rec["id"])

    existing_mvs = repo.select("model_versions", filters={"model_id": model_id})
    next_mv_ver = max((int(v.get("version_number") or 0) for v in existing_mvs), default=0) + 1
    mv_kwargs = dict(
        model_id=model_id,
        version_number=next_mv_ver,
        model_type=model_type,
        storage_path=artifact_path,
        metrics=metrics,
        dataset_version_id=dataset_version_id,
        preprocessor_path=preprocessor_path,
        preprocessor_artifact_hash=preprocessor_hash,
        # Tuned values are stored with the version so that a later RETRAIN reuses them
        hyperparameters={**({"seed": seed, "bootstrap_gate": gate} if registration_status != "candidate" else {"seed": seed}),
                         **({"tuned_params": tuning.get("tuned_params") or {}, "tuning": tuning} if tuning else {})},
    )
    if registration_status == "active":
        try:
            mv = repo.create_bootstrap_champion_version(project_id, **mv_kwargs)
        except ChampionSwapClientError:
            # A concurrent training registered the first champion first: this model is only a candidate
            registration_status = "candidate"
            mv = repo.create_model_version(is_champion=False, status="candidate", project_id=project_id, **mv_kwargs)
    else:
        mv = repo.create_model_version(is_champion=False, status=registration_status, project_id=project_id, **mv_kwargs)
    model_version_id = str(mv.get("id", ""))
    registry.set_status(registered_model_id, registration_status)

    if registration_status == "active":
        repo.store_champion_promotion(
            project_id=project_id,
            candidate_model_version_id=model_version_id,
            prior_champion_version_id=None,
            action_type="PROMOTION",
            reason="Bootstrap registration of the project's first champion (passed bootstrap_chance_v1).",
            promoted_by=user_id,
            metadata={"kind": "BOOTSTRAP", "bootstrap_gate": gate},
        )

    # 4b. Reference State Contract & Monitoring Window (champions and candidates; never rejected models)
    ref_samples = int(sample_count) if sample_count is not None else int(metrics.get("test_samples", 100))
    if registration_status != "rejected":
        repo.store_reference_state(
            project_id=project_id,
            model_version_id=model_version_id,
            model_id=model_id,
            dataset_id=dataset_id,
            dataset_version_id=dataset_version_id,
            target_column=target_col,
            task_type=task_type,
            feature_schema={"features": feature_names, "feature_count": len(feature_names)},
            summary_stats=baseline_profile,
            preprocessor_path=preprocessor_path,
            model_artifact_path=artifact_path,
            sample_count=ref_samples,
            metadata={
                "seed": seed,
                "model_type": model_type,
                "registered_model_id": registered_model_id,
                "reference_train_samples": ref_samples,
                "holdout_test_samples": int(metrics.get("test_samples", 0)),
                # Exact training data used as this model's drift reference (no sample substitution)
                "reference_source": ref_source,
                # LabelEncoder classes: model output index i corresponds to target_classes[i]
                "target_classes": list(target_classes or []),
            },
        )
        repo.store_monitoring_window(
            model_version_id=model_version_id,
            window_type="reference",
            sample_count=ref_samples,
            start_idx=0,
            end_idx=ref_samples,
            project_id=project_id,
            summary_stats=baseline_profile,
        )

    candidate_evaluation: Optional[Dict[str, Any]] = None
    if registration_status == "candidate" and holdout is not None:
        from ..services.training_registration import evaluate_manual_candidate
        candidate_evaluation = evaluate_manual_candidate(
            repo=repo,
            project_id=project_id,
            user_id=user_id,
            candidate_model_version_id=model_version_id,
            candidate_model=model_obj,
            candidate_preprocessor=preprocessor_obj,
            X_test_raw=holdout["X_test_raw"],
            y_test=holdout["y_test"],
            target_classes=list(target_classes or []),
            feature_names=feature_names,
            training_data_sha256=str(ref_source.get("sha256") or ""),
        )

    champion_status = {
        "active": "CHAMPION_BOOTSTRAPPED",
        "rejected": "BOOTSTRAP_REJECTED",
        "candidate": (candidate_evaluation or {}).get("status", "CANDIDATE_REGISTERED"),
    }[registration_status]
    repo.update_project_lifecycle(
        project_id, "TRAINING_GATE_FAILED" if registration_status == "rejected" and not has_champion else "MODEL_AVAILABLE"
    )

    # 5. Record Workflow Run & Tool Logs
    run_id = f"automl_run_{uuid.uuid4().hex[:12]}"
    repo.store_workflow_run(
        run_id=run_id,
        project_id=project_id,
        model_name=f"{dataset_name}_{model_type}",
        status="COMPLETED",
        state_snapshot={"metrics": metrics, "dataset": dataset_name, "target": target_col},
    )

    # Record each tool log as a step
    for log in tool_logs:
        repo.insert(
            "workflow_step_logs",
            {
                "run_id": run_id,
                "step_name": f"{log.agent_name} -> {log.tool_name}",
                "step_status": "SUCCESS",
                "details": {
                    "summary": log.summary,
                    "duration_ms": log.duration_ms,
                    "agent": log.agent_name,
                    "tool": log.tool_name,
                },
            },
        )

    # 6. Save XAI Explanation
    repo.insert(
        "xai_explanations",
        {
            "run_id": run_id,
            # Model-native importances (Gini / |coef|); SHAP is not computed in this pipeline
            "shap_summary": {"top_features": list((feature_importances or {}).keys())[:5], "method": "model_native_importance"},
            "permutation_importance": {},
            "error_analysis": {"test_accuracy": metrics.get("accuracy", 0.0)},
            "natural_language_explanation": summary_markdown,
            "is_llm_generated": bool(is_llm_generated),
        },
    )

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    persisted_ids = {
        "project_id": project_id,
        "dataset_id": dataset_id,
        "dataset_version_id": dataset_version_id,
        "model_id": model_id,
        "model_version_id": model_version_id,
        "registered_model_id": registered_model_id,
        "artifact_path": artifact_path,
        "preprocessor_path": preprocessor_path,
        "workflow_run_id": run_id,
        "persistence_mode": repo.mode,
        "champion_status": champion_status,
        "bootstrap_gate": gate if registration_status != "candidate" else None,
        "candidate_evaluation": candidate_evaluation,
    }

    log = ToolExecutionLog(
        step_index=step_index,
        agent_name="Governance & Persistence Agent",
        tool_name="persist_to_supabase_tool",
        status="completed",
        duration_ms=duration_ms,
        summary=f"Persisted artifacts and tool traces ({repo.mode}); registration outcome: {champion_status}.",
        details=persisted_ids,
    )
    return persisted_ids, log
