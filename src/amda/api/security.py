"""Authentication, Token Verification, Password Hashing, and Server-Side Ownership Enforcement."""

from __future__ import annotations
import os
import time
import hmac
import hashlib
import secrets
import logging
from pathlib import Path
from typing import Dict, Any, Optional
from datetime import datetime, timezone, timedelta
from pydantic import BaseModel
import jwt
from fastapi import HTTPException, Security, status, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from ..persistence import repo
from ..persistence.client import get_supabase_client
from ..storage import ensure_local, local_path_for

logger = logging.getLogger("amda.api.security")

# Environment detection and strict secret enforcement
AMDA_ENV = (os.getenv("AMDA_ENV") or os.getenv("ENVIRONMENT") or "development").strip().lower()
DEV_JWT_SECRET = "amda_dev_secret_local_test_key_do_not_use_in_production_32bytes!"
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24
JWT_ISSUER = "amda-auth"


def get_jwt_secret(env: Optional[str] = None) -> str:
    """Returns cryptographic signing key for JWT tokens with environment-aware enforcement.
    
    In production mode ('production' or 'prod'), AMDA_JWT_SECRET (or JWT_SECRET)
    MUST be explicitly configured with at least 32 characters, otherwise a
    RuntimeError is raised.
    In local development/test mode, falls back to DEV_JWT_SECRET with an audit notice.
    """
    current_env = (env or AMDA_ENV).strip().lower()
    configured_secret = os.getenv("AMDA_JWT_SECRET") or os.getenv("JWT_SECRET")

    if current_env in ("production", "prod"):
        if not configured_secret:
            raise RuntimeError(
                "Production security configuration error: AMDA_JWT_SECRET or JWT_SECRET "
                "environment variable is missing. A secure secret of at least 32 characters is required."
            )
        if len(configured_secret) < 32:
            raise RuntimeError(
                "Production security configuration error: AMDA_JWT_SECRET is too short. "
                "Must be at least 32 characters long."
            )
        if configured_secret in (DEV_JWT_SECRET, "amda_research_local_secret_key_fixed_2026", "change-me", "secret"):
            raise RuntimeError(
                "Production security configuration error: AMDA_JWT_SECRET cannot use default/known development keys."
            )
        return configured_secret

    if not configured_secret:
        # Never fall back to a publicly known key: anyone could forge tokens with it.
        # Use an ephemeral per-process key instead (sessions end on restart).
        logger.warning(
            "AMDA_JWT_SECRET is not set: using an ephemeral per-process JWT key. "
            "Set AMDA_JWT_SECRET (>= 32 chars) to keep sessions valid across restarts."
        )
        return secrets.token_urlsafe(48)

    if configured_secret in (DEV_JWT_SECRET, "amda_research_local_secret_key_fixed_2026", "change-me", "secret"):
        logger.warning("AMDA_JWT_SECRET uses a known development key; do not use it outside local testing.")

    return configured_secret


JWT_SECRET = get_jwt_secret()

security_bearer = HTTPBearer(auto_error=False)


class AuthUser(BaseModel):
    id: str
    email: str
    display_name: str
    role: str = "user"


# ------------------------------------------------------------------------------
# Password Hashing and Verification (PBKDF2-SHA256)
# ------------------------------------------------------------------------------

def hash_password(password: str, iterations: int = 100_000) -> str:
    """Hashes a password using PBKDF2-HMAC-SHA256 with a cryptographically secure random salt."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    """Verifies a plain password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        parts = password_hash.split("$")
        if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
            return False
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected_dk = bytes.fromhex(parts[3])
        actual_dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual_dk, expected_dk)
    except Exception as exc:
        logger.warning(f"Password verification error: {exc}")
        return False


# ------------------------------------------------------------------------------
# JWT Token Generation and Verification
# ------------------------------------------------------------------------------

def create_access_token(
    user_id: str,
    email: str,
    display_name: str,
    role: str = "user",
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Generates a cryptographically signed JWT access token."""
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(hours=JWT_EXPIRATION_HOURS))
    payload = {
        "sub": user_id,
        "email": email,
        "display_name": display_name,
        "role": role,
        "iss": JWT_ISSUER,
        "iat": datetime.now(timezone.utc),
        "exp": expire,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def verify_token(token: str) -> AuthUser:
    """Validates an access token with verified signature and zero silent fallback to local dev keys."""
    if not token or not isinstance(token, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 1. Inspect unverified claims to determine token authority
    try:
        unverified_claims = jwt.decode(token, options={"verify_signature": False})
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid authentication token: Malformed JWT structure ({exc})",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_issuer = unverified_claims.get("iss")

    # 2. Local AMDA token verification (strictly signed by AMDA)
    if token_issuer == JWT_ISSUER:
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM], issuer=JWT_ISSUER)
            user_id = payload.get("sub")
            email = payload.get("email")
            display_name = payload.get("display_name", "")
            role = payload.get("role", "user")

            if not user_id or not email:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Token payload is invalid: missing identity claims",
                    headers={"WWW-Authenticate": "Bearer"},
                )

            return AuthUser(id=str(user_id), email=str(email), display_name=str(display_name), role=str(role))

        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication token has expired. Please log in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid authentication token: {exc}",
                headers={"WWW-Authenticate": "Bearer"},
            )

    # 3. External identity provider verification (Supabase Cloud Auth)
    client = get_supabase_client()
    if client is not None:
        try:
            user_res = client.auth.get_user(token)
            if user_res and user_res.user:
                u = user_res.user
                disp_name = (u.user_metadata or {}).get("display_name") or (u.email or "user").split("@")[0]
                return AuthUser(id=str(u.id), email=u.email or "", display_name=disp_name)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication token rejected by identity provider",
                headers={"WWW-Authenticate": "Bearer"},
            )
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning(f"Supabase auth verification rejected external token: {exc}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication token rejected by identity provider",
                headers={"WWW-Authenticate": "Bearer"},
            )

    # 4. If neither local issuer nor active Supabase client matched
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication token: Unrecognized issuer",
        headers={"WWW-Authenticate": "Bearer"},
    )


# ------------------------------------------------------------------------------
# FastAPI Dependencies
# ------------------------------------------------------------------------------

def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(security_bearer),
) -> AuthUser:
    """Enforces authentication: extracts and verifies Bearer token, returning AuthUser."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please provide a valid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return verify_token(credentials.credentials)


def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(security_bearer),
) -> Optional[AuthUser]:
    """Returns AuthUser if valid Bearer token is provided; otherwise returns None without error."""
    if credentials is None or not credentials.credentials:
        return None
    try:
        return verify_token(credentials.credentials)
    except HTTPException:
        return None


# ------------------------------------------------------------------------------
# Server-Side Project Ownership Enforcement
# ------------------------------------------------------------------------------

def verify_project_ownership(
    project_id: str,
    user: AuthUser,
    required_role: str = "viewer",
) -> Dict[str, Any]:
    """Verifies that the authenticated user owns or is an authorized member of the project."""
    project = repo.get_by_id("projects", project_id)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project '{project_id}' not found",
        )

    owner_id = project.get("owner_id")
    # Ownerless projects are not public: only explicit members may access them.
    if not owner_id or str(owner_id) != str(user.id):
        # Check if project member
        members = repo.select("project_members", filters={"project_id": project_id, "user_id": user.id})
        if not members:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: You do not have permission to access this project",
            )
        member = members[0]
        role = member.get("role", "viewer")
        role_hierarchy = {"viewer": 1, "editor": 2, "admin": 3, "owner": 4}
        if role_hierarchy.get(role, 0) < role_hierarchy.get(required_role, 1):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: Insufficient role '{role}' for this project operation",
            )

    return project


# ------------------------------------------------------------------------------
# Secure Dataset Path Resolution & Traversal Prevention
# ------------------------------------------------------------------------------

UPLOADS_BASE_DIR = Path("data/uploads").resolve()


def resolve_secure_dataset_path(
    dataset_id: str,
    user: AuthUser,
    project_id: Optional[str] = None,
) -> Path:
    """Safely resolves an uploaded dataset path scoped strictly to the authenticated user and authorized projects.
    
    Prevents path traversal, absolute path injection, and cross-user data access.
    """
    if not dataset_id or not isinstance(dataset_id, str):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dataset identifier is required",
        )

    # 1. Reject path traversal sequences and null bytes
    if ".." in dataset_id or "\x00" in dataset_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid dataset path: Path traversal is not permitted",
        )

    user_upload_dir = (UPLOADS_BASE_DIR / str(user.id)).resolve()
    user_upload_dir.mkdir(parents=True, exist_ok=True)

    # Resolve authorized containment directories (user private dir + owned/member projects)
    user_projects = repo.select("projects", filters={"owner_id": user.id})
    memberships = repo.select("project_members", filters={"user_id": user.id})
    authorized_pids = {str(p["id"]) for p in user_projects} | {str(m["project_id"]) for m in memberships}
    if project_id:
        # Verify user has access to requested project_id
        if str(project_id) in authorized_pids:
            authorized_pids.add(str(project_id))
        else:
            # Let verify_project_ownership check or add
            try:
                verify_project_ownership(str(project_id), user, required_role="viewer")
                authorized_pids.add(str(project_id))
            except HTTPException:
                pass

    authorized_containment_dirs = [user_upload_dir] + [
        (UPLOADS_BASE_DIR / pid).resolve() for pid in authorized_pids
    ]

    raw_path = Path(dataset_id)

    # 2. If client passed absolute or relative data/uploads path
    if raw_path.is_absolute():
        # Paths recorded on another machine map to the same file under this server's uploads root
        resolved_path = local_path_for(raw_path)
    else:
        # Check if client passed path prefixed with data/uploads
        try:
            rel = raw_path.relative_to("data/uploads")
            resolved_path = (UPLOADS_BASE_DIR / rel).resolve()
        except ValueError:
            # Client passed relative filename
            matched = False
            # Check if raw_path starts with one of the authorized project IDs or user ID
            for pid in [str(user.id)] + list(authorized_pids):
                if str(raw_path).startswith(f"{pid}/"):
                    resolved_path = (UPLOADS_BASE_DIR / raw_path).resolve()
                    matched = True
                    break
            if not matched:
                if project_id:
                    resolved_path = ((UPLOADS_BASE_DIR / str(project_id)) / raw_path).resolve()
                else:
                    resolved_path = (user_upload_dir / raw_path).resolve()

    # 3. Verify strict containment under authenticated user or authorized project directories
    is_contained = any(resolved_path.is_relative_to(cdir) for cdir in authorized_containment_dirs)
    if not is_contained:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Cannot access datasets belonging to another user or workspace",
        )

    # 4. Confirm existence as a regular file (fetched from durable storage when missing on this server)
    resolved_path = ensure_local(resolved_path)
    if not resolved_path.exists() or not resolved_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset file not found: {raw_path.name}",
        )

    return resolved_path

