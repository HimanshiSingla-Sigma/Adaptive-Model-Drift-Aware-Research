"""Models and Champion Registry API Endpoints with Server-Side Ownership Enforcement."""

from __future__ import annotations
from fastapi import APIRouter, HTTPException, Depends
from typing import Dict, Any, List, Optional
from pathlib import Path
import json

from ...persistence import repo
from ..security import AuthUser, get_current_user, verify_project_ownership

router = APIRouter(prefix="/models", tags=["Models"])


@router.get("")
def list_models(
    project_id: Optional[str] = None,
    user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Lists registered models scoped strictly to user's authorized projects."""
    if project_id:
        verify_project_ownership(project_id, user, required_role="viewer")
        return repo.select("models", filters={"project_id": str(project_id)})

    user_projects = repo.select("projects", filters={"owner_id": user.id})
    memberships = repo.select("project_members", filters={"user_id": user.id})
    user_project_ids = {str(p["id"]) for p in user_projects} | {str(m["project_id"]) for m in memberships}

    all_models = repo.select("models")
    return [m for m in all_models if str(m.get("project_id")) in user_project_ids]


@router.get("/champion")
def get_champion_model(
    project_id: Optional[str] = None,
    project_name: Optional[str] = None,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Retrieves the active champion model metadata for the authorized workspace."""
    active_proj = None

    if project_id:
        active_proj = verify_project_ownership(project_id, user, required_role="viewer")
    elif project_name:
        projs = repo.select("projects", filters={"name": project_name, "owner_id": user.id})
        if projs:
            active_proj = projs[0]
        else:
            all_matching = repo.select("projects", filters={"name": project_name})
            for p in all_matching:
                members = repo.select("project_members", filters={"project_id": str(p["id"]), "user_id": user.id})
                if members:
                    active_proj = p
                    break
    else:
        user_projs = repo.select("projects", filters={"owner_id": user.id})
        if user_projs:
            active_proj = user_projs[0]

    if not active_proj:
        return {"has_champion": False, "message": "No champion model trained yet in this workspace."}

    models = repo.select("models", filters={"project_id": str(active_proj["id"])})
    for m in models:
        mvs = repo.select("model_versions", filters={"model_id": str(m["id"]), "is_champion": True})
        if mvs:
            mv = mvs[0]
            metrics = mv.get("metrics") or {}
            return {
                "has_champion": True,
                "model_name": m.get("name", "Champion Model"),
                "model_type": mv.get("model_type", "RandomForestClassifier"),
                "version_number": mv.get("version_number", 1),
                "metrics": {
                    "metrics": metrics,
                    "confusion_matrix": metrics.get("confusion_matrix", []),
                },
                "created_at": mv.get("created_at"),
            }

    return {"has_champion": False, "message": "No champion model trained yet in this workspace."}


@router.get("/versions")
def list_model_versions(
    project_id: Optional[str] = None,
    model_id: Optional[str] = None,
    user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Lists model versions scoped strictly to authorized projects."""
    if project_id:
        verify_project_ownership(project_id, user, required_role="viewer")
        models = repo.select("models", filters={"project_id": str(project_id)})
        model_ids = {str(m["id"]) for m in models}
        all_mvs = repo.select("model_versions")
        return [mv for mv in all_mvs if str(mv.get("model_id")) in model_ids]

    if model_id:
        model = repo.get_by_id("models", model_id)
        if model and model.get("project_id"):
            verify_project_ownership(model["project_id"], user, required_role="viewer")
        return repo.select("model_versions", filters={"model_id": str(model_id)})

    user_projects = repo.select("projects", filters={"owner_id": user.id})
    memberships = repo.select("project_members", filters={"user_id": user.id})
    user_project_ids = {str(p["id"]) for p in user_projects} | {str(m["project_id"]) for m in memberships}

    user_models = [m for m in repo.select("models") if str(m.get("project_id")) in user_project_ids]
    user_model_ids = {str(m["id"]) for m in user_models}

    all_mvs = repo.select("model_versions")
    return [mv for mv in all_mvs if str(mv.get("model_id")) in user_model_ids]


@router.get("/history")
def get_mlflow_model_history(
    model_name: Optional[str] = None,
    project_id: Optional[str] = None,
    user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Retrieves historical timeline of models from MLflow Model Registry scoped to authenticated user."""
    if project_id:
        verify_project_ownership(project_id, user, required_role="viewer")
    from ...integrations.mlflow import mlflow_tracker
    return mlflow_tracker.get_model_history(model_name=model_name, project_id=project_id, owner_id=user.id)
