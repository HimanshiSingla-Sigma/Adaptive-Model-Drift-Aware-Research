"""AutoML API Routes: Dataset Ingestion, Sample Catalog, and Multi-Agent Pipeline Execution."""

from __future__ import annotations
import os
import uuid
import shutil
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
import pandas as pd
from fastapi import APIRouter, UploadFile, File, Form, HTTPException

from ...data.samples import list_sample_catalogue, load_sample_dataset
from ...agents.automl_pipeline import run_automl_multi_agent_pipeline

logger = logging.getLogger("amda.api.automl")
router = APIRouter(prefix="/automl", tags=["AutoML Agent Studio"])

UPLOADS_DIR = Path("data/uploads")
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
    user_id: Optional[str] = None
    project_name: Optional[str] = None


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


@router.post("/upload-dataset", response_model=DatasetPreviewResponse)
async def upload_dataset(file: UploadFile = File(...)):
    """Uploads a user CSV file, validates structure, and returns column preview."""
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files (.csv) are currently supported.")

    file_id = f"{uuid.uuid4().hex[:10]}_{file.filename}"
    file_path = UPLOADS_DIR / file_id

    try:
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        df = pd.read_csv(file_path)
    except Exception as exc:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=400, detail=f"Failed to parse uploaded CSV: {exc}")

    return _build_dataset_preview(
        df=df,
        dataset_id=str(file_path),
        dataset_name=file.filename.replace(".csv", ""),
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
def run_pipeline(req: RunPipelineRequest):
    """Executes the Autonomous AutoML Multi-Agent Pipeline with explicit tool calling."""
    # 1. Resolve Dataframe
    df: Optional[pd.DataFrame] = None
    dataset_name = req.dataset_name or "Custom_Dataset"

    if req.sample_id:
        try:
            df = load_sample_dataset(req.sample_id)
            catalog = {item["id"]: item for item in list_sample_catalogue()}
            dataset_name = catalog.get(req.sample_id, {}).get("name", req.sample_id)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=f"Sample dataset load failed: {exc}")
    elif req.dataset_id:
        file_path = Path(req.dataset_id)
        if not file_path.exists():
            raise HTTPException(status_code=404, detail=f"Uploaded dataset file not found: {req.dataset_id}")
        try:
            df = pd.read_csv(file_path)
            dataset_name = file_path.stem.split("_", 1)[-1]
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed to read dataset file: {exc}")
    else:
        raise HTTPException(status_code=400, detail="Must provide either 'dataset_id' from upload or 'sample_id'.")

    if req.target_column not in df.columns:
        raise HTTPException(
            status_code=400,
            detail=f"Target column '{req.target_column}' does not exist in dataset. Columns: {list(df.columns)}"
        )

    # 2. Run Autonomous Multi-Agent Pipeline
    try:
        result = run_automl_multi_agent_pipeline(
            df=df,
            dataset_name=dataset_name,
            target_column=req.target_column,
            model_type=req.model_type,
            test_size=req.test_size,
            seed=req.seed,
            missing_strategy=req.missing_strategy,
            scaling=req.scaling,
            user_id=req.user_id,
            project_name=req.project_name,
        )
        return result
    except Exception as exc:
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
def get_project_status(project_name: Optional[str] = None, project_id: Optional[str] = None):
    """Inspects project to determine if it needs cold-start training or is ready for AMDA drift monitoring."""
    from ...persistence.repository import AMDARepository
    repo = AMDARepository()
    projects = []
    if project_id:
        p = repo.get_by_id("projects", project_id)
        if p:
            projects = [p]
    elif project_name:
        projects = repo.select("projects", filters={"name": project_name})
    if not projects:
        projects = repo.list_projects()

    if not projects:
        return {
            "has_champion": False,
            "recommended_mode": "cold_start_training",
            "message": "No existing project found. Please train an initial Champion Model.",
        }

    active_proj = projects[0]
    proj_id = str(active_proj["id"])

    # Check for models in this project
    models = repo.select("models", filters={"project_id": proj_id})
    if not models:
        models = repo.select("models")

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
        return {
            "project_id": proj_id,
            "project_name": active_proj.get("name"),
            "has_champion": False,
            "recommended_mode": "cold_start_training",
            "message": "Project exists but has no active Champion Model. Run cold-start training first.",
        }

    # Find associated dataset
    datasets = repo.select("datasets", filters={"project_id": proj_id})
    dataset_name = datasets[0].get("name", "Baseline Dataset") if datasets else "Baseline Dataset"

    return {
        "project_id": proj_id,
        "project_name": active_proj.get("name"),
        "has_champion": True,
        "recommended_mode": "amda_drift_adaptation",
        "champion_model": {
            "name": champion_model_name,
            "model_type": champion_mv.get("model_type", "random_forest"),
            "version_number": champion_mv.get("version_number", 1),
            "macro_f1": champion_mv.get("metrics", {}).get("macro_f1", 0.80),
            "accuracy": champion_mv.get("metrics", {}).get("accuracy", 0.85),
        },
        "baseline_dataset": {
            "name": dataset_name,
        },
    }


@router.post("/run-drift-pipeline")
def run_drift_pipeline(req: RunDriftPipelineRequest):
    """Executes the AMDA Drift Detection & Algorithm 1 Adaptation Multi-Agent Pipeline."""
    from ...agents.drift_adaptation_pipeline import run_amda_drift_adaptation_pipeline
    from ...persistence.repository import AMDARepository

    repo = AMDARepository()
    cur_df: Optional[pd.DataFrame] = None
    ref_df: Optional[pd.DataFrame] = None
    dataset_name = "Streaming_Batch"

    # 1. Resolve current batch data
    if req.sample_id:
        try:
            cur_df = load_sample_dataset(req.sample_id)
            catalog = {item["id"]: item for item in list_sample_catalogue()}
            item_info = catalog.get(req.sample_id, {})
            dataset_name = item_info.get("name", req.sample_id)
            # Find baseline counterpart for reference
            baseline_id = item_info.get("baseline_pair_id", "telecom_churn")
            ref_df = load_sample_dataset(baseline_id)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=f"Failed to load sample drift batch: {exc}")
    elif req.dataset_id:
        file_path = Path(req.dataset_id)
        if not file_path.exists():
            raise HTTPException(status_code=404, detail=f"Uploaded file not found: {req.dataset_id}")
        try:
            cur_df = pd.read_csv(file_path)
            dataset_name = file_path.stem
            # For reference: if no separate reference file provided, use telecom_churn as baseline or first half
            if "heart" in dataset_name.lower():
                ref_df = load_sample_dataset("heart_disease")
            elif "elec" in dataset_name.lower():
                ref_df = load_sample_dataset("elec2")
            else:
                ref_df = load_sample_dataset("telecom_churn")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed to parse CSV: {exc}")
    else:
        raise HTTPException(status_code=400, detail="Must provide 'sample_id' or 'dataset_id'.")

    # 2. Resolve project & champion
    proj_name = req.project_name or "AMDA Project"
    proj_id = req.project_id or f"proj_{uuid.uuid4().hex[:8]}"

    # Execute Drift & Adaptation Multi-Agent Pipeline
    try:
        res = run_amda_drift_adaptation_pipeline(
            project_id=proj_id,
            project_name=proj_name,
            dataset_name=dataset_name,
            target_column=req.target_column,
            cur_df=cur_df,
            ref_df=ref_df,
            champion_model_type="random_forest",
            champion_macro_f1=0.72,
            has_labels=req.has_labels,
        )
        return res
    except Exception as exc:
        logger.error(f"AMDA Drift Adaptation pipeline error: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Drift pipeline execution error: {exc}")
