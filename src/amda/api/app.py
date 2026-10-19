"""FastAPI Central Application for AMDA Autonomous MLOps Platform."""

from __future__ import annotations
import logging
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

logger = logging.getLogger("amda.api")


def create_app() -> FastAPI:
    """Builds and configures the FastAPI AMDA application."""
    app = FastAPI(
        title="AMDA: Adaptive Model Drift-Aware Autonomous MLOps Platform",
        description="Dataset-agnostic, research-grade adaptive MLOps backend connecting statistical drift, deterministic policies, LangGraph orchestration, Groq explanation, and Supabase persistence.",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # CORS configuration for frontend
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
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

    return app


app = create_app()
