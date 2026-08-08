"""
JWT authentication middleware for protected routes
"""
import uuid
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from ..security.jwt_handler import decode_access_token
from ..logging_config import logger
import jwt

# Routes that don't require authentication
PUBLIC_ROUTES = {
    "/",
    "/health",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/logout",
    "/api/auth/refresh",
    "/api/auth/forgot-password",
    "/api/auth/reset-password",
    "/api/extension-version",
    "/api/extension-downloads",
    "/api/agent-usage/",
    "/api/agent-usage/summary",
    "/api/agent-usage/timeseries",
    "/api/agent-usage/install-ping",
    "/api/agent-usage/daily-active",
}

# Routes that start with these prefixes don't require auth
PUBLIC_PREFIXES = [
    "/api/agents",  # GET agents is public; POST requires auth (handled in route)
    "/api/catalog",  # GET catalog listings are public; uploads/sync require auth
]


class AuthMiddleware(BaseHTTPMiddleware):
    """
    JWT authentication middleware.
    Validates token and attaches user_id to request state.
    """

    async def dispatch(self, request: Request, call_next):
        # Allow all non-API routes (static files, frontend pages) without auth
        if not request.url.path.startswith("/api/"):
            return await call_next(request)

        # Allow public routes without auth
        if request.url.path in PUBLIC_ROUTES:
            return await call_next(request)

        # Allow OPTIONS (preflight CORS requests)
        if request.method == "OPTIONS":
            return await call_next(request)

        # Allow public prefix routes for GET methods
        for prefix in PUBLIC_PREFIXES:
            if request.url.path.startswith(prefix) and request.method == "GET":
                return await call_next(request)

        # Extract token from Authorization header
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            return JSONResponse(
                status_code=401,
                content={"error": "Authorization required", "code": "AUTH_REQUIRED"},
            )

        token = auth_header.split(" ", 1)[1]

        try:
            payload = decode_access_token(token)
            user_id = payload.get("sub")
            if not user_id:
                raise jwt.InvalidTokenError("Missing subject")

            # Attach user_id to request state for route handlers
            request.state.user_id = uuid.UUID(user_id)
            request.state.token = token

        except jwt.ExpiredSignatureError:
            return JSONResponse(
                status_code=401,
                content={"error": "Token expired", "code": "TOKEN_EXPIRED"},
            )
        except (jwt.InvalidTokenError, ValueError) as e:
            logger.warning("Auth middleware rejected token", error=str(e))
            return JSONResponse(
                status_code=401,
                content={"error": "Invalid token", "code": "TOKEN_INVALID"},
            )

        return await call_next(request)
