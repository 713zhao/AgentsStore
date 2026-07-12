"""
CORS middleware configuration
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from ..config import settings


def setup_cors(app: FastAPI) -> None:
    """Configure CORS middleware for the FastAPI application."""

    # In development, allow all origins; in production, restrict to known origins
    # PLUS any host on the app's own dev ports (3000/8000/8001) via regex — this
    # is an internal tool commonly accessed by IP/hostname from another machine
    # ("remote PC"), not just literal localhost/127.0.0.1, and without this the
    # browser silently CORS-blocks fetches like /extension-version, leaving the
    # AAP install modal stuck on "Loading the current version…" forever.
    allow_origin_regex = None
    if settings.debug:
        allow_origins = ["*"]
    else:
        allow_origins = [
            "https://agentmanager.dev",
            "https://www.agentmanager.dev",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
            "http://localhost:8001",
            "http://127.0.0.1:8001",
        ]
        allow_origin_regex = r"^https?://[^/]+:(3000|8000|8001)$"

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_origin_regex=allow_origin_regex,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
            "Origin",
            "X-Requested-With",
        ],
        expose_headers=["X-Total-Count", "X-Page", "X-Limit", "Content-Disposition", "Content-Type"],
        max_age=86400,  # 24 hours preflight cache
    )
