"""Authentication API Routes with Supabase Cloud Auth and Fallback Support."""

from __future__ import annotations
import uuid
import logging
from typing import Dict, Any, Optional
from pydantic import BaseModel, EmailStr
from fastapi import APIRouter, HTTPException, Depends, status

from ...persistence.client import get_supabase_client
from ...persistence.repository import AMDARepository
from ..security import (
    AuthUser,
    create_access_token,
    hash_password,
    verify_password,
    get_current_user,
)

logger = logging.getLogger("amda.api.auth")
router = APIRouter(prefix="/auth", tags=["Authentication"])


class SignUpRequest(BaseModel):
    email: str
    password: str
    display_name: Optional[str] = None


class LoginRequest(BaseModel):
    email: str
    password: str


class AuthResponse(BaseModel):
    user: AuthUser
    access_token: str
    token_type: str = "bearer"
    project: Dict[str, Any]
    persistence_mode: str


@router.post("/signup", response_model=AuthResponse)
def sign_up(req: SignUpRequest):
    """Registers a new user in Supabase Auth or local store, creates user profile and default workspace."""
    repo = AMDARepository()
    client = get_supabase_client()
    display_name = req.display_name or req.email.split("@")[0].capitalize()
    user_id = str(uuid.uuid4())
    token = None

    # Check local users first to prevent duplicate registrations in local fallback
    existing_local = repo.select("local_users", filters={"email": req.email})
    if existing_local:
        raise HTTPException(status_code=400, detail="An account with this email already exists. Sign in instead.")

    # 1. Supabase Cloud Auth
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
            logger.warning(f"Supabase auth.sign_up notice: {exc}. Operating via local security engine.")

    # 2. Local credential store
    pw_hash = hash_password(req.password)
    user_record = {
        "id": user_id,
        "email": req.email,
        "display_name": display_name,
        "password_hash": pw_hash,
    }
    repo.insert("local_users", user_record)

    # Profile: reused when an earlier, interrupted sign-up already created it (Supabase Auth returns the same id)
    profile_record = {
        "id": user_id,
        "email": req.email,
        "display_name": display_name,
    }
    if not repo.get_by_id("profiles", user_id):
        repo.insert("profiles", profile_record)

    # 3. Create cryptographically signed access token if not returned by Supabase
    if not token:
        token = create_access_token(user_id=user_id, email=req.email, display_name=display_name)

    # 4. Workspace bound to the user (an existing one is reused, so a retried sign-up never duplicates it)
    owned = repo.select("projects", filters={"owner_id": user_id})
    project_record = owned[0] if owned else repo.create_project(
        name=f"{display_name}'s MLOps Workspace",
        description=f"Personal adaptive MLOps research workspace for {req.email}",
        owner_id=user_id,
    )

    return AuthResponse(
        user=AuthUser(id=user_id, email=req.email, display_name=display_name),
        access_token=token,
        project=project_record,
        persistence_mode=repo.mode,
    )


@router.post("/login", response_model=AuthResponse)
def login(req: LoginRequest):
    """Authenticates user with Supabase Auth or local store and returns active workspace."""
    repo = AMDARepository()
    client = get_supabase_client()
    user_id = None
    display_name = req.email.split("@")[0].capitalize()
    token = None

    # 1. Attempt Supabase Cloud Auth
    if client is not None:
        try:
            auth_res = client.auth.sign_in_with_password({
                "email": req.email,
                "password": req.password,
            })
            if auth_res.user:
                user_id = str(auth_res.user.id)
                disp = (auth_res.user.user_metadata or {}).get("display_name")
                if disp:
                    display_name = disp
            if auth_res.session and auth_res.session.access_token:
                token = auth_res.session.access_token
        except Exception as exc:
            logger.warning(f"Supabase auth.sign_in_with_password notice: {exc}. Trying local store.")

    # 2. Check local users store if Supabase was not used or failed
    if not user_id:
        local_users = repo.select("local_users", filters={"email": req.email})
        if not local_users:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        matched_user = local_users[0]
        if not verify_password(req.password, matched_user.get("password_hash", "")):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user_id = str(matched_user["id"])
        display_name = matched_user.get("display_name", display_name)

    if not token:
        token = create_access_token(user_id=user_id, email=req.email, display_name=display_name)

    # 3. Find existing project owned by this user
    user_projects = repo.select("projects", filters={"owner_id": user_id})
    if user_projects:
        project = user_projects[0]
    else:
        project = repo.create_project(
            name=f"{display_name}'s MLOps Workspace",
            description=f"Personal adaptive MLOps research workspace for {req.email}",
            owner_id=user_id,
        )

    return AuthResponse(
        user=AuthUser(id=user_id, email=req.email, display_name=display_name),
        access_token=token,
        project=project,
        persistence_mode=repo.mode,
    )


@router.get("/me")
def get_current_user_session(user: AuthUser = Depends(get_current_user)):
    """Returns current verified active user session and active user workspace."""
    repo = AMDARepository()
    user_projects = repo.select("projects", filters={"owner_id": user.id})
    active_project = user_projects[0] if user_projects else None

    return {
        "authenticated": True,
        "user": user.model_dump(),
        "mode": repo.mode,
        "default_project": active_project,
    }


# ------------------------------------------------------------------------------------------------------------------
# Google sign-in (Google Identity Services). The browser obtains a Google ID token; the backend verifies it with
# Google's public keys and issues the usual AMDA session. Configure GOOGLE_CLIENT_ID (comma-separated for several).
# ------------------------------------------------------------------------------------------------------------------

# Stored as the password hash of Google-only accounts: not a PBKDF2 hash, so password login can never match it.
GOOGLE_ONLY_PASSWORD_HASH = "!google-oauth"


class GoogleSignInRequest(BaseModel):
    credential: str


def _google_client_ids() -> list[str]:
    import os
    raw = os.getenv("GOOGLE_CLIENT_ID") or os.getenv("AMDA_GOOGLE_CLIENT_ID") or ""
    return [c.strip() for c in raw.split(",") if c.strip()]


def verify_google_credential(credential: str, client_ids: list[str]) -> Dict[str, Any]:
    """Verifies a Google ID token (signature, expiry, issuer, audience) and returns its claims."""
    from google.oauth2 import id_token as google_id_token
    from google.auth.transport import requests as google_requests

    claims = google_id_token.verify_oauth2_token(credential, google_requests.Request(), audience=client_ids)
    if claims.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise ValueError("Unexpected token issuer")
    return claims


@router.get("/providers")
def auth_providers():
    """Public sign-in options for the frontend (the Google client ID is public by design)."""
    client_ids = _google_client_ids()
    return {"google_client_id": client_ids[0] if client_ids else None}


@router.post("/google", response_model=AuthResponse)
def google_sign_in(req: GoogleSignInRequest):
    """Signs in (or creates an account) with a verified Google identity and returns an AMDA session."""
    client_ids = _google_client_ids()
    if not client_ids:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Google sign-in is not configured on this server.")
    try:
        claims = verify_google_credential(req.credential, client_ids)
    except Exception as exc:
        logger.info(f"Rejected Google credential: {type(exc).__name__}")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Google sign-in could not be verified. Please try again.")

    email = str(claims.get("email") or "").strip().lower()
    if not email or claims.get("email_verified") is not True:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Your Google account email is not verified.")

    repo = AMDARepository()
    existing = repo.select("local_users", filters={"email": email})
    if existing:
        # Same verified email as an existing AMDA account: sign in to that account
        user_record = existing[0]
        user_id = str(user_record["id"])
        display_name = user_record.get("display_name") or claims.get("name") or email.split("@")[0].capitalize()
    else:
        user_id = str(uuid.uuid4())
        display_name = claims.get("name") or email.split("@")[0].capitalize()
        repo.insert("local_users", {
            "id": user_id,
            "email": email,
            "display_name": display_name,
            "password_hash": GOOGLE_ONLY_PASSWORD_HASH,
        })

    if not repo.get_by_id("profiles", user_id):
        repo.insert("profiles", {"id": user_id, "email": email, "display_name": display_name})

    owned = repo.select("projects", filters={"owner_id": user_id})
    project_record = owned[0] if owned else repo.create_project(
        name=f"{display_name}'s MLOps Workspace",
        description=f"Personal adaptive MLOps research workspace for {email}",
        owner_id=user_id,
    )

    token = create_access_token(user_id=user_id, email=email, display_name=display_name)
    return AuthResponse(
        user=AuthUser(id=user_id, email=email, display_name=display_name),
        access_token=token,
        project=project_record,
        persistence_mode=repo.mode,
    )
