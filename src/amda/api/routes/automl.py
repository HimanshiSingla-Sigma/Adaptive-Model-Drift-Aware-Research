"""AutoML API Routes: Dataset Ingestion, Sample Catalog, and Multi-Agent Pipeline Execution."""

from __future__ import annotations
import os
import csv
import uuid
import shutil
import hashlib
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
import pandas as pd
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends

from ...data.samples import list_sample_catalogue, load_sample_dataset
from .datasets import MAX_UPLOAD_SIZE
from ...models.artifacts import file_sha256
from ...storage import StorageError, persist
from ...agents.automl_pipeline import run_automl_multi_agent_pipeline
from ..security import (
    AuthUser,
    get_current_user,
    verify_project_ownership,
    resolve_secure_dataset_path,
)

logger = logging.getLogger("amda.api.automl")
router = APIRouter(prefix="/automl", tags=["AutoML Agent Studio"])

UPLOADS_DIR = Path("data/uploads").resolve()
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)


class ColumnSummary(BaseModel):
    name: str
    dtype: str
    missing_count: int
    unique_count: int
    sample_values: List[Any]


class DatasetPreviewResponse(BaseModel):
    dataset_id: str
    dataset_name: str
    row_count: int
    column_count: int
    columns: List[ColumnSummary]
    preview_rows: List[Dict[str, Any]]
    recommended_target: str
    source_type: str # 'upload' or 'sample'


class RunPipelineRequest(BaseModel):
    dataset_id: Optional[str] = None
    sample_id: Optional[str] = None
    dataset_name: Optional[str] = None
    target_column: str
    model_type: str = "random_forest"
    test_size: float = Field(default=0.2, ge=0.05, le=0.5)
    seed: int = 42
    missing_strategy: str = "median"
    scaling: str = "standard"
    # Stratified k-fold cross-validated grid search on the training partition before the final fit
    tune_hyperparameters: bool = True
    cv_folds: int = Field(default=5, ge=2, le=10)
    user_id: Optional[str] = None
    project_name: Optional[str] = None
    project_id: Optional[str] = None


def _build_dataset_preview(df: pd.DataFrame, dataset_id: str, dataset_name: str, source_type: str) -> DatasetPreviewResponse:
    columns_info: List[ColumnSummary] = []
    
    # Recommend target column: look for common target names
    lower_cols = [c.lower() for c in df.columns]
    target_candidates = ["churn", "target", "class", "label", "outcome", "status", "heart_disease", "y"]
    recommended_target = df.columns[-1] # fallback to last column
    for cand in target_candidates:
        if cand in lower_cols:
            idx = lower_cols.index(cand)
            recommended_target = df.columns[idx]
            break

    for col in df.columns:
        series = df[col]
        dtype_str = "numeric" if pd.api.types.is_numeric_dtype(series) else "categorical"
        missing = int(series.isnull().sum())
        uniques = int(series.nunique())
        samples = series.dropna().head(3).tolist()
        columns_info.append(ColumnSummary(
            name=col,
            dtype=dtype_str,
            missing_count=missing,
            unique_count=uniques,
            sample_values=samples,
        ))

    preview_rows = df.head(5).fillna("").to_dict(orient="records")

    return DatasetPreviewResponse(
        dataset_id=dataset_id,
        dataset_name=dataset_name,
        row_count=len(df),
        column_count=len(df.columns),
        columns=columns_info,
        preview_rows=preview_rows,
        recommended_target=recommended_target,
        source_type=source_type,
    )


def _find_duplicate_header_columns(file_path: Path) -> List[str]:
    """Returns header names that appear more than once (pandas would silently rename them)."""
    with open(file_path, "r", encoding="utf-8", errors="replace", newline="") as f:
        header = next(csv.reader(f), [])
    seen, dupes = set(), []
    for name in (h.strip() for h in header):
        if name in seen and name not in dupes:
            dupes.append(name)
        seen.add(name)
    return dupes


@router.post("/upload-dataset", response_model=DatasetPreviewResponse)
async def upload_dataset(
    file: UploadFile = File(...),
    project_id: Optional[str] = Form(None),
    user: AuthUser = Depends(get_current_user),
):
    """Uploads a user CSV file, validates structure, and returns column preview with user and project isolation."""
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files (.csv) are currently supported.")

    if project_id:
        verify_project_ownership(project_id, user, required_role="editor")

    safe_filename = Path(file.filename).name
    target_dir = (UPLOADS_DIR / str(project_id if project_id else user.id)).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    file_id = f"{uuid.uuid4().hex[:10]}_{safe_filename}"
    file_path = target_dir / file_id

    # Stream to disk with the same server-side size limit as /datasets/upload, hashing as we go
    hasher = hashlib.sha256()
    total_bytes = 0
    try:
        with open(file_path, "wb") as buffer:
            while chunk := await file.read(1024 * 1024):
                total_bytes += len(chunk)
                if total_bytes > MAX_UPLOAD_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds maximum allowed size of {MAX_UPLOAD_SIZE // (1024 * 1024)}MB.",
                    )
                hasher.update(chunk)
                buffer.write(chunk)
    except HTTPException:
        if file_path.exists():
            file_path.unlink()
        raise
    except Exception as exc:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=500, detail="Failed to save uploaded file.") from exc

    if total_bytes == 0:
        file_path.unlink()
        raise HTTPException(status_code=400, detail="Uploaded file is empty (0 bytes).")

    try:
        duplicate_columns = _find_duplicate_header_columns(file_path)
        df = pd.read_csv(file_path)
    except Exception as exc:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=400, detail=f"Failed to parse uploaded CSV: {exc}")

    if duplicate_columns:
        file_path.unlink()
        raise HTTPException(status_code=400, detail=f"Uploaded CSV has duplicate column names: {duplicate_columns}")

    if len(df) == 0:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=400, detail="Uploaded CSV contains 0 rows.")
    file_sha256 = hasher.hexdigest()

    # Durable copy before the dataset is registered; a failure must not leave a record pointing at a lost file
    try:
        persist(file_path)
    except StorageError as exc:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=503, detail=f"Could not store the dataset durably: {exc}")

    if project_id:
        from ...persistence.repository import AMDARepository
        repo = AMDARepository()
        dataset_name = safe_filename.replace(".csv", "")
        # Resolve target candidate
        lower_cols = [c.lower() for c in df.columns]
        target_candidates = ["churn", "target", "class", "label", "outcome", "status", "y"]
        rec_target = df.columns[-1]
        for cand in target_candidates:
            if cand in lower_cols:
                rec_target = df.columns[lower_cols.index(cand)]
                break

        ds = repo.register_dataset(
            project_id=project_id,
            name=dataset_name,
            task_type="binary_classification",
            target_column=rec_target,
        )
        repo.create_dataset_version(
            dataset_id=str(ds["id"]),
            version_number=1,
            row_count=len(df),
            column_count=len(df.columns),
            sha256_hash=file_sha256,
            storage_path=str(file_path),
            feature_names=[c for c in df.columns if c != rec_target],
        )
        repo.update_project_lifecycle(project_id, "DATASET_REGISTERED")

    return _build_dataset_preview(
        df=df,
        dataset_id=str(file_path),
        dataset_name=safe_filename.replace(".csv", ""),
        source_type="upload",
    )


@router.get("/sample-datasets")
def get_sample_catalogue():
    """Lists pre-configured benchmark and clinical sample datasets."""
    return list_sample_catalogue()


@router.post("/load-sample", response_model=DatasetPreviewResponse)
def load_sample(sample_id: str):
    """Loads a 1-click sample dataset and returns schema and row preview."""
    try:
        df = load_sample_dataset(sample_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    catalog = {item["id"]: item for item in list_sample_catalogue()}
    name = catalog.get(sample_id, {}).get("name", sample_id)

    return _build_dataset_preview(
        df=df,
        dataset_id=sample_id,
        dataset_name=name,
        source_type="sample",
    )


@router.post("/run-pipeline")
def run_pipeline(
    req: RunPipelineRequest,
    user: AuthUser = Depends(get_current_user),
):
    """Executes the Autonomous AutoML Multi-Agent Pipeline with verified server-side identity."""
    # 1. Resolve Dataframe safely
    df: Optional[pd.DataFrame] = None
    dataset_name = req.dataset_name or "Custom_Dataset"
    # Exact provenance of the training data; monitoring uses it as the project reference (never a substitute sample)
    reference_source: Dict[str, Any] = {}

    if req.sample_id:
        catalog = {item["id"]: item for item in list_sample_catalogue()}
        if req.sample_id not in catalog:
            raise HTTPException(status_code=404, detail=f"Sample dataset '{req.sample_id}' not found in catalogue")
        try:
            df = load_sample_dataset(req.sample_id)
            dataset_name = catalog.get(req.sample_id, {}).get("name", req.sample_id)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=f"Sample dataset load failed: {exc}")
        reference_source = {"type": "sample", "sample_id": req.sample_id}
    elif req.dataset_id:
        file_path = resolve_secure_dataset_path(req.dataset_id, user, project_id=req.project_id)
        try:
            df = pd.read_csv(file_path)
            dataset_name = file_path.stem.split("_", 1)[-1]
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed to read dataset file: {exc}")
        reference_source = {"type": "upload", "path": str(file_path), "sha256": file_sha256(file_path)}
    else:
        raise HTTPException(status_code=400, detail="Must provide either 'dataset_id' from upload or 'sample_id'.")

    if req.target_column not in df.columns:
        raise HTTPException(
            status_code=400,
            detail=f"Target column '{req.target_column}' does not exist in dataset. Columns: {list(df.columns)}"
        )

    if len(df) < 10:
        raise HTTPException(
            status_code=400,
            detail=f"Dataset has only {len(df)} rows. Minimum 10 rows required for stratified training and evaluation."
        )

    # 1b. Validate supported supervised models
    supported_models = {
        "random_forest",
        "rf",
        "gradient_boosting",
        "gbm",
        "logistic_regression",
        "lr",
        "decision_tree",
        "dt",
    }
    clean_model_type = req.model_type.lower().replace("-", "_").replace(" ", "_")
    if clean_model_type not in supported_models:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported model type '{req.model_type}'. Genuinely supported models are: "
                f"random_forest, gradient_boosting, logistic_regression, decision_tree."
            ),
        )

    # 1c. Validate classification target classes
    classification_models = {
        "random_forest",
        "rf",
        "gradient_boosting",
        "gbm",
        "logistic_regression",
        "lr",
        "decision_tree",
        "dt",
    }
    if clean_model_type in classification_models:
        valid_targets = df[req.target_column].dropna()
        if len(valid_targets) < 10:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Target column '{req.target_column}' contains only {len(valid_targets)} non-null labeled rows. "
                    f"A minimum of 10 valid labeled rows are required for supervised classification."
                ),
            )
        unique_classes = valid_targets.nunique()
        if unique_classes < 2:
            single_val = valid_targets.iloc[0] if len(valid_targets) > 0 else "None"
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Classification target column '{req.target_column}' contains only {unique_classes} distinct class "
                    f"('{single_val}'). Supervised classification requires at least 2 distinct classes."
                ),
            )

    # Resolve authoritative identity and project scope
    from ...persistence.repository import AMDARepository
    repo = AMDARepository()
    effective_user_id = user.id
    active_project = None

    if req.project_id:
        active_project = verify_project_ownership(req.project_id, user, required_role="editor")
    elif req.project_name:
        user_projs = repo.select("projects", filters={"name": req.project_name, "owner_id": user.id})
        if user_projs:
            active_project = user_projs[0]
        else:
            active_project = repo.create_project(name=req.project_name, owner_id=user.id)
    else:
        user_projs = repo.select("projects", filters={"owner_id": user.id})
        if user_projs:
            active_project = user_projs[0]
        else:
            active_project = repo.create_project(name=f"{user.display_name}'s MLOps Workspace", owner_id=user.id)

    active_project_id = str(active_project["id"])
    active_project_name = str(active_project["name"])

    # Set project lifecycle status to TRAINING_IN_PROGRESS
    repo.update_project_lifecycle(active_project_id, "TRAINING_IN_PROGRESS")

    # 2. Run Autonomous Multi-Agent Pipeline
    try:
        result = run_automl_multi_agent_pipeline(
            df=df,
            dataset_name=dataset_name,
            target_column=req.target_column,
            model_type=clean_model_type,
            test_size=req.test_size,
            seed=req.seed,
            missing_strategy=req.missing_strategy,
            scaling=req.scaling,
            user_id=effective_user_id,
            project_name=active_project_name,
            project_id=active_project_id,
            reference_source=reference_source,
            tune_hyperparameters=req.tune_hyperparameters,
            cv_folds=req.cv_folds,
        )
        # Lifecycle reflects the gated outcome (set during persistence); a rejected first model is not available
        if result.get("champion_status") != "BOOTSTRAP_REJECTED":
            repo.update_project_lifecycle(active_project_id, "MODEL_AVAILABLE")
        return result
    except Exception as exc:
        repo.update_project_lifecycle(active_project_id, "TRAINING_FAILED")
        logger.error(f"AutoML Multi-Agent pipeline failed: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Pipeline execution error: {exc}")


class RunDriftPipelineRequest(BaseModel):
    project_id: Optional[str] = None
    project_name: Optional[str] = None
    dataset_id: Optional[str] = None
    sample_id: Optional[str] = None
    target_column: str = "churn"
    has_labels: bool = True


@router.get("/project-status")
def get_project_status(
    project_name: Optional[str] = None,
    project_id: Optional[str] = None,
    user: AuthUser = Depends(get_current_user),
):
    """Inspects project to determine if it needs cold-start training or is ready for AMDA drift monitoring."""
    from ...persistence.repository import AMDARepository
    repo = AMDARepository()
    active_proj = None

    if project_id:
        active_proj = verify_project_ownership(project_id, user, required_role="viewer")
    elif project_name:
        projs = repo.select("projects", filters={"name": project_name, "owner_id": user.id})
        if projs:
            active_proj = projs[0]
        else:
            all_m = repo.select("projects", filters={"name": project_name})
            for p in all_m:
                if repo.select("project_members", filters={"project_id": str(p["id"]), "user_id": user.id}):
                    active_proj = p
                    break
    else:
        projs = repo.select("projects", filters={"owner_id": user.id})
        if projs:
            active_proj = projs[0]

    if not active_proj:
        return {
            "has_champion": False,
            "recommended_mode": "cold_start_training",
            "message": "Fresh workspace. Please upload a dataset and train your initial Champion Model.",
        }

    proj_id = str(active_proj["id"])

    # Check for models STRICTLY in this specific project (never fall back to global models!)
    datasets = repo.select("datasets", filters={"project_id": proj_id})
    models = repo.select("models", filters={"project_id": proj_id})
    persisted_status = active_proj.get("lifecycle_status", "CREATED")

    if not models:
        lifecycle = "DATASET_REGISTERED" if datasets else persisted_status
        return {
            "project_id": proj_id,
            "project_name": active_proj.get("name"),
            "lifecycle_status": lifecycle,
            "has_champion": False,
            "recommended_mode": "cold_start_training",
            "message": "Workspace is fresh. No Champion Model trained yet in this project. Upload your dataset to begin.",
        }

    champion_mv = None
    champion_model_name = "Champion Model"
    for m in models:
        m_id = str(m["id"])
        mvs = repo.select("model_versions", filters={"model_id": m_id, "is_champion": True})
        if mvs:
            champion_mv = mvs[0]
            champion_model_name = m.get("name", "Champion Model")
            break

    if not champion_mv:
        lifecycle = "DATASET_REGISTERED" if datasets else persisted_status
        return {
            "project_id": proj_id,
            "project_name": active_proj.get("name"),
            "lifecycle_status": lifecycle,
            "has_champion": False,
            "recommended_mode": "cold_start_training",
            "message": "Project exists but has no active Champion Model. Run cold-start training first.",
        }

    # Find associated dataset in this project
    datasets = repo.select("datasets", filters={"project_id": proj_id})
    dataset_name = datasets[0].get("name", "Baseline Dataset") if datasets else "Baseline Dataset"

    return {
        "project_id": proj_id,
        "project_name": active_proj.get("name"),
        "lifecycle_status": "MODEL_AVAILABLE",
        "has_champion": True,
        "recommended_mode": "amda_drift_adaptation",
        "champion_model": {
            "name": champion_model_name,
            # Report only recorded values; missing metrics stay null rather than plausible-looking defaults
            "model_type": champion_mv.get("model_type"),
            "version_number": champion_mv.get("version_number"),
            "macro_f1": (champion_mv.get("metrics") or {}).get("macro_f1"),
            "accuracy": (champion_mv.get("metrics") or {}).get("accuracy"),
        },
        "baseline_dataset": {
            "name": dataset_name,
        },
        # Exact data the champion was trained on, so the UI can offer only matching batches and never
        # monitor the training data against itself
        "reference_source": _champion_reference_source(repo, proj_id, str(champion_mv.get("id"))),
    }


def _champion_reference_source(repo: Any, project_id: str, model_version_id: str) -> Dict[str, Any]:
    """Training source recorded on the champion's reference state (type, sample_id or path only)."""
    ref_state = repo.get_reference_state(project_id, model_version_id=model_version_id) or {}
    source = (ref_state.get("metadata") or {}).get("reference_source") or {}
    return {k: v for k, v in source.items() if k in ("type", "sample_id", "path")}


@router.post("/run-drift-pipeline")
def run_drift_pipeline(
    req: RunDriftPipelineRequest,
    user: AuthUser = Depends(get_current_user),
):
    """Executes the AMDA Stage 4.0 project-scoped deterministic drift monitoring foundation."""
    from ...services.monitoring_service import monitoring_service
    from ...persistence.repository import AMDARepository

    repo = AMDARepository()
    active_proj = None

    if req.project_id:
        active_proj = verify_project_ownership(req.project_id, user, required_role="editor")
    elif req.project_name:
        projs = repo.select("projects", filters={"name": req.project_name, "owner_id": user.id})
        if projs:
            active_proj = projs[0]

    if not active_proj:
        user_projs = repo.select("projects", filters={"owner_id": user.id})
        if user_projs:
            active_proj = user_projs[0]
        else:
            active_proj = repo.create_project(
                name=req.project_name or f"{user.display_name}'s Drift Workspace",
                owner_id=user.id,
            )

    proj_id = str(active_proj["id"])

    # Execute Stage 4.0 deterministic monitoring foundation
    try:
        eval_result = monitoring_service.evaluate_project_monitoring(
            project_id=proj_id,
            user=user,
            dataset_id=req.dataset_id,
            sample_id=req.sample_id,
        )

        drift_rep = eval_result.get("drift_report", {})
        aggregate_sev = drift_rep.get("aggregate_severity", 0.0)

        return {
            "status": "success",
            "monitoring_run_id": eval_result.get("monitoring_run_id"),
            "batch_name": eval_result.get("batch_name"),
            "target_column": req.target_column,
            "sample_count": eval_result.get("sample_count"),
            "reference_sample_count": eval_result.get("reference_sample_count"),
            "champion_model": eval_result.get("champion_model"),
            "reference_state": eval_result.get("reference_state"),
            "drift_report": {
                "drift_severity": aggregate_sev,
                "aggregate_severity": aggregate_sev,
                "severity_category": drift_rep.get("severity_category", "low"),
                "top_drifting_features": drift_rep.get("top_drifting_features", []),
                "feature_metrics": drift_rep.get("feature_metrics", {}),
                "weights_used": drift_rep.get("weights_used", {}),
            },
            "performance": eval_result.get("performance", {}),
            "lineage": eval_result.get("lineage", {}),
            "policy_decision": {
                "action": "MONITORED",
                "reason": "Stage 4.0 Foundation: Multi-metric distribution drift evaluation completed. Model adaptation is inactive.",
            },
            "adaptation_triggered": False,
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"AMDA Drift Monitoring execution error: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Drift monitoring execution error: {exc}")
