"""Models and Champion Registry API Endpoints."""

from __future__ import annotations
from fastapi import APIRouter, HTTPException
from typing import Dict, Any, List
from pathlib import Path
import json

from ...persistence import repo

router = APIRouter(prefix="/models", tags=["Models"])


@router.get("")
def list_models() -> List[Dict[str, Any]]:
    """Lists registered models."""
    return repo.select("models")


@router.get("/champion")
def get_champion_model() -> Dict[str, Any]:
    """Retrieves the active champion model metadata and holdout evaluation metrics."""
    meta_path = Path("artifacts/models/ELEC2_Champion_Classifier/v1/metadata.json")
    if not meta_path.exists():
        raise HTTPException(status_code=404, detail="Champion model metadata not found on disk")

    with open(meta_path, "r") as f:
        meta = json.load(f)
    return meta


@router.get("/versions")
def list_model_versions() -> List[Dict[str, Any]]:
    """Lists all model versions across incumbent and candidate models."""
    return repo.select("model_versions")
