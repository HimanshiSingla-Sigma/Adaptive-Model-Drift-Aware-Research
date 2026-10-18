"""Projects Management API Endpoints."""

from __future__ import annotations
from fastapi import APIRouter, HTTPException
from typing import Dict, Any, List
from pydantic import BaseModel, Field

from ...persistence import repo

router = APIRouter(prefix="/projects", tags=["Projects"])


class CreateProjectRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    description: str = Field(default="")


@router.get("")
def list_projects() -> List[Dict[str, Any]]:
    """Lists all registered projects."""
    return repo.list_projects()


@router.post("", status_code=201)
def create_project(req: CreateProjectRequest) -> Dict[str, Any]:
    """Creates a new project record."""
    return repo.create_project(name=req.name, description=req.description)


@router.get("/{project_id}")
def get_project(project_id: str) -> Dict[str, Any]:
    """Retrieves a project by ID."""
    p = repo.get_by_id("projects", project_id)
    if not p:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found")
    return p
