"""Projects Management API Endpoints with Strict Server-Side Ownership Enforcement."""

from __future__ import annotations
from pathlib import Path
from fastapi import APIRouter, HTTPException, Depends, status
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field

from ...persistence import repo
from ..security import AuthUser, get_current_user, verify_project_ownership

router = APIRouter(prefix="/projects", tags=["Projects"])


class CreateProjectRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    description: str = Field(default="")


class UpdateProjectRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    description: Optional[str] = None


@router.get("")
def list_projects(user: AuthUser = Depends(get_current_user)) -> List[Dict[str, Any]]:
    """Lists projects owned by or shared with the authenticated user."""
    # 1. Projects where user is direct owner
    owned_projects = repo.select("projects", filters={"owner_id": user.id})

    # 2. Projects where user is explicitly added as a member
    memberships = repo.select("project_members", filters={"user_id": user.id})
    member_proj_ids = {m["project_id"] for m in memberships}

    additional_projects = []
    for pid in member_proj_ids:
        if not any(p["id"] == pid for p in owned_projects):
            p = repo.get_by_id("projects", pid)
            if p:
                additional_projects.append(p)

    return [_with_lifecycle_summary(p) for p in owned_projects + additional_projects]


def _with_lifecycle_summary(project: Dict[str, Any]) -> Dict[str, Any]:
    """Adds the recorded champion version and its training data name (null when there is none)."""
    out = dict(project)
    out["champion_version"] = None
    out["champion_training_data"] = None
    champ = repo.get_champion_model_version(str(project["id"]))
    if champ:
        _, mv = champ
        out["champion_version"] = mv.get("version_number")
        ref = repo.get_reference_state(str(project["id"]), model_version_id=str(mv.get("id"))) or {}
        source = (ref.get("metadata") or {}).get("reference_source") or {}
        if source.get("type") == "sample":
            out["champion_training_data"] = f"sample: {source.get('sample_id')}"
        elif source.get("path"):
            out["champion_training_data"] = Path(str(source["path"])).name
    return out


@router.post("", status_code=201)
def create_project(req: CreateProjectRequest, user: AuthUser = Depends(get_current_user)) -> Dict[str, Any]:
    """Creates a new project record authoritatively owned by the authenticated user."""
    return repo.create_project(name=req.name, description=req.description, owner_id=user.id)


@router.get("/{project_id}")
def get_project(project_id: str, user: AuthUser = Depends(get_current_user)) -> Dict[str, Any]:
    """Retrieves a project by ID with strict ownership validation and full persisted lifecycle state."""
    proj = verify_project_ownership(project_id, user, required_role="viewer")

    # Query datasets in this project
    datasets = repo.select("datasets", filters={"project_id": project_id})

    # Query models in this project
    models = repo.select("models", filters={"project_id": project_id})
    champion_model = None
    for m in models:
        mvs = repo.select("model_versions", filters={"model_id": str(m["id"]), "is_champion": True})
        if mvs:
            mv = mvs[0]
            champion_model = {
                "model_id": str(m["id"]),
                "model_name": m.get("name"),
                "version_number": mv.get("version_number", 1),
                "model_type": mv.get("model_type"),
                "metrics": mv.get("metrics", {}),
                "storage_path": mv.get("storage_path"),
                "preprocessor_path": mv.get("preprocessor_path"),
                "created_at": mv.get("created_at"),
            }
            break

    # Query reference state
    ref_state = repo.get_reference_state(project_id)

    # Compute authoritative lifecycle status
    persisted_status = proj.get("lifecycle_status", "CREATED")
    if champion_model is not None:
        status = "MODEL_AVAILABLE"
    elif persisted_status == "TRAINING_IN_PROGRESS":
        status = "TRAINING_IN_PROGRESS"
    elif persisted_status == "TRAINING_FAILED":
        status = "TRAINING_FAILED"
    elif len(datasets) > 0:
        status = "DATASET_REGISTERED"
    else:
        status = "CREATED"

    enriched = dict(proj)
    enriched["lifecycle_status"] = status
    enriched["has_dataset"] = len(datasets) > 0
    enriched["has_champion"] = champion_model is not None
    enriched["dataset_count"] = len(datasets)
    enriched["model_count"] = len(models)
    enriched["datasets"] = datasets
    enriched["models"] = models
    enriched["champion_model"] = champion_model
    enriched["reference_state"] = ref_state
    return enriched


@router.get("/{project_id}/reference-state")
def get_project_reference_state(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Retrieves the project-specific reference state baseline for continuous drift monitoring."""
    verify_project_ownership(project_id, user, required_role="viewer")
    ref = repo.get_reference_state(project_id)
    if not ref:
        raise HTTPException(
            status_code=404,
            detail=f"No reference state baseline found for project '{project_id}'. Train a Champion Model first."
        )
    return ref


@router.put("/{project_id}")
def update_project(
    project_id: str,
    req: UpdateProjectRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Updates project metadata with ownership validation."""
    verify_project_ownership(project_id, user, required_role="editor")
    updates = {}
    if req.name is not None:
        updates["name"] = req.name
        updates["slug"] = req.name.lower().replace(" ", "-").replace("_", "-")
    if req.description is not None:
        updates["description"] = req.description

    updated = repo.update("projects", project_id, updates)
    if not updated:
        raise HTTPException(status_code=500, detail="Failed to update project")
    return updated


@router.delete("/{project_id}", status_code=200)
def delete_project(project_id: str, user: AuthUser = Depends(get_current_user)) -> Dict[str, Any]:
    """Deletes a project record with strict owner-only validation."""
    verify_project_ownership(project_id, user, required_role="owner")
    success = repo.delete("projects", project_id)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to delete project")
    return {"status": "success", "message": f"Project '{project_id}' deleted successfully"}
