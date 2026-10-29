"""FastAPI Central Application for AMDA Autonomous MLOps Platform."""

from __future__ import annotations
import logging
from typing import Optional
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, FileResponse
from dotenv import load_dotenv

load_dotenv()

from .routes.health import router as health_router
from .routes.projects import router as projects_router
from .routes.datasets import router as datasets_router
from .routes.models import router as models_router
from .routes.monitoring import router as monitoring_router
from .routes.policy import router as policy_router
from .routes.orchestration import router as orchestration_router
from .routes.research import router as research_router
from .routes.auth import router as auth_router
from .routes.automl import router as automl_router
from .routes.adaptation import router as adaptation_router
from ..persistence.repository import PersistenceError

logger = logging.getLogger("amda.api")


def get_cors_origins(env: Optional[str] = None) -> list[str]:
    """Resolves and validates permitted CORS origins based on deployment environment.

    In production mode ('production' or 'prod'), AMDA_ALLOWED_ORIGINS (or ALLOWED_ORIGINS)
    MUST be explicitly configured with valid HTTP/HTTPS URLs. Wildcards ('*') are
    strictly rejected to prevent cross-origin credential leakage.
    In development / test mode, defaults to explicit local frontend development hosts.
    """
    import os
    from urllib.parse import urlparse

    current_env = (env or os.getenv("AMDA_ENV") or os.getenv("ENVIRONMENT") or "development").strip().lower()
    raw_origins = os.getenv("AMDA_ALLOWED_ORIGINS") or os.getenv("ALLOWED_ORIGINS") or os.getenv("CORS_ALLOWED_ORIGINS")

    if current_env in ("production", "prod"):
        if not raw_origins or not raw_origins.strip():
            raise RuntimeError(
                "Production security configuration error: AMDA_ALLOWED_ORIGINS (or ALLOWED_ORIGINS) "
                "environment variable is missing. Explicit frontend origins are required in production."
            )
        origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
        if not origins:
            raise RuntimeError(
                "Production security configuration error: AMDA_ALLOWED_ORIGINS contains no valid origins."
            )
        for origin in origins:
            if origin == "*":
                raise RuntimeError(
                    "Production security configuration error: Wildcard origins ('*') are strictly "
                    "forbidden in production environment."
                )
            parsed = urlparse(origin)
            if not parsed.scheme or not parsed.netloc or parsed.scheme not in ("http", "https"):
                raise RuntimeError(
                    f"Production security configuration error: Invalid origin format '{origin}'. "
                    "Must include valid scheme and host (e.g. https://app.amda.ai)."
                )
        return origins

    # Development / Test mode
    if raw_origins and raw_origins.strip():
        return [o.strip() for o in raw_origins.split(",") if o.strip()]

    # Standard local development origins for Vite / React / Swagger UI
    return [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]


def create_app() -> FastAPI:
    """Builds and configures the FastAPI AMDA application."""
    app = FastAPI(
        title="AMDA: Adaptive Model Drift-Aware Autonomous MLOps Platform",
        description="Dataset-agnostic, research-grade adaptive MLOps backend connecting statistical drift, deterministic policies, LangGraph orchestration, Groq explanation, and Supabase persistence.",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # Environment-driven CORS configuration
    cors_origins = get_cors_origins()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Durable backend failures surface explicitly instead of silently diverging into memory
    @app.exception_handler(PersistenceError)
    async def persistence_exception_handler(request: Request, exc: PersistenceError):
        logger.error(f"Persistence failure on {request.url.path}: {exc}")
        return JSONResponse(
            status_code=503,
            content={
                "error": "PersistenceUnavailable",
                "message": "The durable data store rejected or could not complete this operation. No state was recorded locally.",
                "path": request.url.path,
            },
        )

    # Global Exception Handler
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.error(f"Unhandled API error on {request.url.path}: {exc}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={
                "error": "InternalServerError",
                "message": str(exc),
                "path": request.url.path,
            },
        )

    # Static Frontend mounting
    frontend_dist = Path("frontend/dist")
    if frontend_dist.is_dir():
        app.mount("/dashboard", StaticFiles(directory=str(frontend_dist), html=True), name="dashboard")
        assets_dir = frontend_dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    # Root endpoint
    @app.get("/")
    def root(request: Request):
        accept = request.headers.get("accept", "")
        if "text/html" in accept and not accept.startswith("*/*"):
            index_path = frontend_dist / "index.html"
            if index_path.exists():
                return FileResponse(index_path)
        return {
            "name": "AMDA Autonomous MLOps Platform API",
            "version": "1.0.0",
            "docs": "/docs",
            "health": "/api/v1/health",
            "dashboard": "/dashboard",
        }

    # Mount API v1 Routers
    api_v1_prefix = "/api/v1"
    app.include_router(health_router, prefix=api_v1_prefix)
    app.include_router(projects_router, prefix=api_v1_prefix)
    app.include_router(datasets_router, prefix=api_v1_prefix)
    app.include_router(models_router, prefix=api_v1_prefix)
    app.include_router(monitoring_router, prefix=api_v1_prefix)
    app.include_router(policy_router, prefix=api_v1_prefix)
    app.include_router(orchestration_router, prefix=api_v1_prefix)
    app.include_router(research_router, prefix=api_v1_prefix)
    app.include_router(auth_router, prefix=api_v1_prefix)
    app.include_router(automl_router, prefix=api_v1_prefix)
    app.include_router(adaptation_router, prefix=api_v1_prefix)

    return app


app = create_app()
