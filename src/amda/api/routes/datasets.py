"""Datasets Management and Profiling API Endpoints."""

from __future__ import annotations
from fastapi import APIRouter, HTTPException
from typing import Dict, Any, List
from pathlib import Path
import pandas as pd
from pydantic import BaseModel, Field

from ...persistence import repo
from ...data.profiling import profile_dataset
from ...config.loader import load_dataset_config

router = APIRouter(prefix="/datasets", tags=["Datasets"])


class RegisterDatasetRequest(BaseModel):
    project_id: str
    name: str
    task_type: str = "binary_classification"
    target_column: str = "class"


@router.get("")
def list_datasets() -> List[Dict[str, Any]]:
    """Lists registered datasets."""
    return repo.select("datasets")


@router.post("", status_code=201)
def register_dataset(req: RegisterDatasetRequest) -> Dict[str, Any]:
    """Registers a new dataset."""
    return repo.register_dataset(
        project_id=req.project_id,
        name=req.name,
        task_type=req.task_type,
        target_column=req.target_column,
    )


@router.get("/{dataset_id}/profile")
def get_dataset_profile(dataset_id: str) -> Dict[str, Any]:
    """Returns the statistical profile of a dataset (defaulting to ELEC2 if local)."""
    data_path = Path("amda_notebook.ipynb/electricity-normalized.csv")
    if not data_path.exists():
        raise HTTPException(status_code=404, detail="Dataset file not found on disk")

    df = pd.read_csv(data_path, nrows=1000)
    profile = profile_dataset(df, target_column="class")
    return profile.to_dict()
