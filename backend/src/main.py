"""
FastAPI Application Entry Point
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
import asyncio
import os

from .logging_config import setup_logging, logger
from .middleware.cors import setup_cors
from .middleware.error_handler import ErrorHandlerMiddleware
from .middleware.rate_limit import RateLimitMiddleware
from .middleware.auth import AuthMiddleware
from .cache import init_redis, close_redis
from .database import init_db, create_tables
from .config import settings
from .api import api_router, include_routes

# Register routes at import time so they are available before lifespan
include_routes()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifecycle context manager"""
    setup_logging()
    logger.info("Application starting up", storage_backend=settings.storage_backend)

    # Initialize database engine
    init_db()

    # For SQLite: auto-create tables on first run
    if settings.storage_backend.lower() == "sqlite":
        await create_tables()
        logger.info("SQLite tables ensured")

    # Initialize Redis (non-blocking; app works without it)
    await init_redis()

    sync_task = None
    if settings.storage_backend.lower() != "json":
        sync_task = asyncio.create_task(_catalog_sync_loop())

    logger.info("Application startup complete")
    try:
        yield
    finally:
        if sync_task:
            sync_task.cancel()
            try:
                await sync_task
            except asyncio.CancelledError:
                pass

    # Cleanup
    await close_redis()
    logger.info("Application shutdown complete")


async def _catalog_sync_loop():
    """Sync the database with the git main branch and personal branches on startup and daily."""
    from . import database as database_module
    from .services.git_catalog_service import GitCatalogService

    interval = max(settings.git_catalog_sync_interval_hours, 1) * 60 * 60
    while True:
        try:
            if database_module.async_session is not None:
                async with database_module.async_session() as session:
                    service = GitCatalogService(session)
                    result = await service.sync_all()
                    logger.info(
                        "Git catalog sync complete",
                        synced=result.get("synced"),
                        personal_branches=result.get("synced_personal_branches"),
                        project_branches=result.get("synced_project_branches"),
                    )
        except Exception as exc:
            logger.warning("Git catalog sync failed", error=str(exc))
        await asyncio.sleep(interval)


app = FastAPI(
    title="VS Code Agent Manager API",
    description="API for discovering, installing, and managing VS Code agents",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# Setup CORS (must be first middleware)
setup_cors(app)

# Add custom middleware (order matters: outermost = first to process request)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(AuthMiddleware)
app.add_middleware(ErrorHandlerMiddleware)

# Mount API router
app.include_router(api_router)

# NOTE: Frontend is served separately on port 3000
# Static files mount removed to avoid conflicts with API routes
# See frontend/index.html for the frontend app

# In production, uncomment below to serve frontend from backend:
# frontend_dir = os.path.join(os.path.dirname(__file__), "..", "..", "frontend")
# if os.path.isdir(frontend_dir):
#     app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")


@app.get("/health", tags=["System"])
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "version": "1.0.0"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.src.main:app", host="0.0.0.0", port=8001, reload=True)
