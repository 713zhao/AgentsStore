"""
FastAPI Application Entry Point
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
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

    logger.info("Application startup complete")
    yield

    # Cleanup
    await close_redis()
    logger.info("Application shutdown complete")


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
    uvicorn.run("backend.src.main:app", host="0.0.0.0", port=8000, reload=True)
