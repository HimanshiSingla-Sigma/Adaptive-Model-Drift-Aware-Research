"""Datasets Management and Profiling API Endpoints with Project Isolation."""

from __future__ import annotations
import uuid
import hashlib
from fastapi import APIRouter, HTTPException, Depends, Query, UploadFile, File, Form
from typing import Dict, Any, List, Optional
from pathlib import Path
import pandas as pd
from pydantic import BaseModel, Field

from ...persistence import repo
from ...data.profiling import profile_dataset
from ...config.loader import load_dataset_config
from ..security import AuthUser, get_current_user, verify_project_ownership
from ...storage import StorageError, persist

router = APIRouter(prefix="/datasets", tags=["Datasets"])

MAX_UPLOAD_SIZE = 50 * 1024 * 1024  # 50 MB
UPLOADS_BASE_DIR = Path("data/uploads").resolve()
UPLOADS_BASE_DIR.mkdir(parents=True, exist_ok=True)


class RegisterDatasetRequest(BaseModel):
    project_id: str
    name: str
    task_type: str = "binary_classification"
    target_column: str = "class"


@router.get("")
def list_datasets(
    project_id: Optional[str] = None,
    user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Lists registered datasets scoped strictly to authorized user projects."""
    if project_id:
        verify_project_ownership(project_id, user)
        return repo.select("datasets", filters={"project_id": project_id})

    # Return datasets across all user's projects
    user_projects = repo.select("projects", filters={"owner_id": user.id})
    user_project_ids = {p["id"] for p in user_projects}

    all_datasets = repo.select("datasets")
    return [d for d in all_datasets if d.get("project_id") in user_project_ids]


@router.post("", status_code=201)
def register_dataset(
    req: RegisterDatasetRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Registers a new dataset under an authorized project."""
    verify_project_ownership(req.project_id, user, required_role="editor")
    ds = repo.register_dataset(
        project_id=req.project_id,
        name=req.name,
        task_type=req.task_type,
        target_column=req.target_column,
    )
    repo.update_project_lifecycle(req.project_id, "DATASET_REGISTERED")
    return ds


@router.post("/upload", status_code=201)
async def upload_dataset_to_project(
    file: UploadFile = File(...),
    project_id: str = Form(...),
    name: Optional[str] = Form(None),
    task_type: str = Form("binary_classification"),
    target_column: Optional[str] = Form(None),
    purpose: str = Form("training"),
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Uploads, validates, registers a dataset into an authorized project with strict tenant containment."""
    verify_project_ownership(project_id, user, required_role="editor")

    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV tabular files (.csv) are supported.")

    safe_filename = Path(file.filename).name
    safe_stem = "".join(c for c in Path(safe_filename).stem if c.isalnum() or c in ("_", "-")).strip() or "dataset"
    dataset_display_name = (name or safe_stem).strip()

    # Secure project upload containment directory
    project_upload_dir = (UPLOADS_BASE_DIR / str(project_id)).resolve()
    if not project_upload_dir.is_relative_to(UPLOADS_BASE_DIR):
        raise HTTPException(status_code=400, detail="Invalid project path")
    project_upload_dir.mkdir(parents=True, exist_ok=True)

    file_id = f"{uuid.uuid4().hex[:12]}_{safe_stem}.csv"
    file_path = (project_upload_dir / file_id).resolve()
    if not file_path.is_relative_to(project_upload_dir):
        raise HTTPException(status_code=400, detail="Path traversal attempt detected")

    # Read and check size streamingly
    total_bytes = 0
    try:
        with open(file_path, "wb") as buffer:
            while chunk := await file.read(1024 * 1024):  # 1MB chunks
                total_bytes += len(chunk)
                if total_bytes > MAX_UPLOAD_SIZE:
                    buffer.close()
                    if file_path.exists():
                        file_path.unlink()
                    raise HTTPException(
                        status_code=400,
                        detail=f"File exceeds maximum allowed size of {MAX_UPLOAD_SIZE // (1024*1024)}MB."
                    )
                buffer.write(chunk)
    except HTTPException:
        raise
    except Exception as exc:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=500, detail=f"Failed to save uploaded file: {exc}")

    if total_bytes == 0:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=400, detail="Uploaded file is empty (0 bytes).")

    # Parse and validate dataframe
    try:
        df = pd.read_csv(file_path)
    except Exception as parse_exc:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=400, detail=f"Malformed CSV: {parse_exc}")

    if len(df) == 0:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=400, detail="Uploaded CSV contains 0 rows of data.")

    if len(df.columns) < 2:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=400, detail=f"Uploaded CSV must contain at least 2 columns (found {len(df.columns)}).")

    # Resolve target column
    resolved_target = target_column
    if not resolved_target or resolved_target not in df.columns:
        lower_cols = [c.lower() for c in df.columns]
        target_candidates = ["target", "label", "class", "churn", "outcome", "status", "y"]
        for cand in target_candidates:
            if cand in lower_cols:
                resolved_target = df.columns[lower_cols.index(cand)]
                break
        if not resolved_target:
            resolved_target = df.columns[-1]

    # Calculate SHA-256 hash
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            hasher.update(b)
    file_sha256 = hasher.hexdigest()

    # Durable copy before the dataset is registered; a failure must not leave a record pointing at a lost file
    try:
        persist(file_path)
    except StorageError as exc:
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=503, detail=f"Could not store the dataset durably: {exc}")

    # Register dataset
    ds = repo.register_dataset(
        project_id=project_id,
        name=dataset_display_name,
        task_type=task_type,
        target_column=resolved_target,
    )
    dataset_id = str(ds["id"])

    # Create dataset version
    dv = repo.create_dataset_version(
        dataset_id=dataset_id,
        version_number=1,
        row_count=len(df),
        column_count=len(df.columns),
        sha256_hash=file_sha256,
        storage_path=str(file_path),
        feature_names=[c for c in df.columns if c != resolved_target],
    )
    dataset_version_id = str(dv.get("id", ""))

    # Compute and cache data profile
    profile = profile_dataset(df, target_column=resolved_target)
    repo.insert(
        "data_profiles",
        {
            "dataset_id": dataset_id,
            "dataset_version_id": dataset_version_id,
            "row_count": len(df),
            "column_count": len(df.columns),
            "null_count_total": int(df.isnull().sum().sum()),
            "summary_stats": profile.to_dict(),
        },
    )

    # Update project lifecycle status (do not regress MODEL_AVAILABLE for monitoring batches)
    current_proj = repo.get_by_id("projects", project_id)
    curr_status = current_proj.get("lifecycle_status", "CREATED") if current_proj else "CREATED"
    if purpose != "monitoring" or curr_status == "CREATED":
        repo.update_project_lifecycle(project_id, "DATASET_REGISTERED")

    columns_info = []
    for col in df.columns:
        series = df[col]
        dtype_str = "numeric" if pd.api.types.is_numeric_dtype(series) else "categorical"
        columns_info.append({
            "name": col,
            "dtype": dtype_str,
            "missing_count": int(series.isnull().sum()),
            "unique_count": int(series.nunique()),
            "sample_values": series.dropna().head(3).tolist(),
        })

    return {
        "status": "success",
        "dataset_id": dataset_id,
        "dataset_version_id": dataset_version_id,
        "project_id": project_id,
        "dataset_name": dataset_display_name,
        "purpose": purpose,
        "target_column": resolved_target,
        "row_count": len(df),
        "column_count": len(df.columns),
        "storage_path": str(file_path),
        "sha256_hash": file_sha256,
        "columns": columns_info,
        "preview_rows": df.head(5).fillna("").to_dict(orient="records"),
        "recommended_target": resolved_target,
    }


@router.get("/{dataset_id}")
def get_dataset(
    dataset_id: str,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Retrieves dataset metadata verifying project authorization."""
    ds = repo.get_by_id("datasets", dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail=f"Dataset '{dataset_id}' not found")
    if not ds.get("project_id"):
        raise HTTPException(status_code=403, detail="Access denied: dataset is not bound to an authorized project")
    verify_project_ownership(ds["project_id"], user, required_role="viewer")
    versions = repo.select("dataset_versions", filters={"dataset_id": dataset_id})
    res = dict(ds)
    res["versions"] = versions
    return res


@router.get("/{dataset_id}/profile")
def get_dataset_profile(
    dataset_id: str,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Returns the statistical profile of a dataset verifying project authorization."""
    ds = repo.get_by_id("datasets", dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail=f"Dataset '{dataset_id}' not found")

    if not ds.get("project_id"):
        raise HTTPException(status_code=403, detail="Access denied: dataset is not bound to an authorized project")
    verify_project_ownership(ds["project_id"], user, required_role="viewer")

    # 1. Check if statistical profile already cached in database
    data_profiles = repo.select("data_profiles", filters={"dataset_id": dataset_id})
    if data_profiles and data_profiles[0].get("summary_stats"):
        return data_profiles[0]["summary_stats"]
    if data_profiles and data_profiles[0].get("profile_json"):
        return data_profiles[0]["profile_json"]

    # 2. Check dataset versions for storage path
    dvs = repo.select("dataset_versions", filters={"dataset_id": dataset_id})
    for dv in dvs:
        sp = dv.get("storage_path")
        if sp:
            p = Path(sp)
            if p.exists() and p.is_file():
                df = pd.read_csv(p)
                profile = profile_dataset(df, target_column=ds.get("target_column", "class"))
                return profile.to_dict()

    # 3. If dataset is registered as the ELEC2 benchmark dataset in authorized project
    if ds.get("name") in ("electricity", "elec2", "electricity-normalized", "ELEC2_Benchmark"):
        data_path = Path("amda_notebook.ipynb/electricity-normalized.csv")
        if data_path.exists():
            df = pd.read_csv(data_path, nrows=1000)
            profile = profile_dataset(df, target_column=ds.get("target_column", "class"))
            return profile.to_dict()

    raise HTTPException(status_code=404, detail=f"Dataset file or profile for '{dataset_id}' not found on disk")
