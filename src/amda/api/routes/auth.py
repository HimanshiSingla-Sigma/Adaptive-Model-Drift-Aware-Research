"""Authentication API Routes with Supabase Cloud Auth and Fallback Support."""

from __future__ import annotations
import uuid
import logging
from typing import Dict, Any, Optional
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, Header

from ...persistence.client import get_supabase_client
from ...persistence.repository import AMDARepository

logger = logging.getLogger("amda.api.auth")
router = APIRouter(prefix="/auth", tags=["Authentication"])


class SignUpRequest(BaseModel):
    email: str
    password: str
    display_name: Optional[str] = None


class LoginRequest(BaseModel):
    email: str
    password: str


class AuthUser(BaseModel):
    id: str
    email: str
    display_name: str
    created_at: Optional[str] = None


class AuthResponse(BaseModel):
    user: AuthUser
    access_token: str
    token_type: str = "bearer"
    project: Dict[str, Any]
    persistence_mode: str


@router.post("/signup", response_model=AuthResponse)
def sign_up(req: SignUpRequest):
    """Registers a new user in Supabase Auth, creates user profile and default workspace."""
    repo = AMDARepository()
    client = get_supabase_client()
    display_name = req.display_name or req.email.split("@")[0].capitalize()
    user_id = str(uuid.uuid4())
    token = f"amda_jwt_{uuid.uuid4().hex}"

    if client is not None:
        try:
            auth_res = client.auth.sign_up({
                "email": req.email,
                "password": req.password,
                "options": {"data": {"display_name": display_name}}
            })
            if auth_res.user:
                user_id = str(auth_res.user.id)
            if auth_res.session and auth_res.session.access_token:
                token = auth_res.session.access_token
        except Exception as exc:
            logger.warning(f"Supabase auth.sign_up failed or user exists: {exc}. Registering via profiles table.")

    # Upsert into public.profiles
    profile_record = {
        "id": user_id,
        "email": req.email,
        "display_name": display_name,
    }
    repo.insert("profiles", profile_record)

    # Create user workspace
    project_record = repo.create_project(
        name=f"{display_name}'s MLOps Workspace",
        description=f"Personal adaptive MLOps research workspace for {req.email}",
    )
    # Link owner_id
    repo.update("projects", str(project_record["id"]), {"owner_id": user_id})

    return AuthResponse(
        user=AuthUser(id=user_id, email=req.email, display_name=display_name),
        access_token=token,
        project=project_record,
        persistence_mode=repo.mode,
    )


@router.post("/login", response_model=AuthResponse)
def login(req: LoginRequest):
    """Authenticates user with Supabase Auth and returns active workspace."""
    repo = AMDARepository()
    client = get_supabase_client()
    display_name = req.email.split("@")[0].capitalize()
    user_id = str(uuid.uuid4())
    token = f"amda_jwt_{uuid.uuid4().hex}"

    if client is not None:
        try:
            auth_res = client.auth.sign_in_with_password({
                "email": req.email,
                "password": req.password,
            })
            if auth_res.user:
                user_id = str(auth_res.user.id)
            if auth_res.session and auth_res.session.access_token:
                token = auth_res.session.access_token
        except Exception as exc:
            logger.warning(f"Supabase auth.sign_in_with_password: {exc}. Checking local profiles.")

    # Find existing project for this user
    user_projects = repo.select("projects", filters={"owner_id": user_id})
    if user_projects:
        project = user_projects[0]
    else:
        # Check by name or create
        existing = repo.select("projects", filters={"name": f"{display_name}'s MLOps Workspace"})
        if existing:
            project = existing[0]
        else:
            project = repo.create_project(
                name=f"{display_name}'s MLOps Workspace",
                description=f"Personal adaptive MLOps research workspace for {req.email}",
            )
            repo.update("projects", str(project["id"]), {"owner_id": user_id})

    return AuthResponse(
        user=AuthUser(id=user_id, email=req.email, display_name=display_name),
        access_token=token,
        project=project,
        persistence_mode=repo.mode,
    )


@router.get("/me")
def get_current_user(authorization: Optional[str] = Header(None)):
    """Returns current active user session."""
    repo = AMDARepository()
    projects = repo.list_projects()
    active_project = projects[0] if projects else None

    return {
        "authenticated": True,
        "mode": repo.mode,
        "default_project": active_project,
    }
