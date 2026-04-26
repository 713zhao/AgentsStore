"""
Rate limiting middleware - enforces per-operation rate limits
"""
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from ..services.rate_limiter import RateLimiterService, RateLimitExceeded
from ..cache import get_redis
from ..logging_config import logger

# Map path patterns to operation names for rate limit lookup
OPERATION_MAP = {
    "/api/agents/search": "search",
    "/api/agents/install": "install",
    "/api/agents": "search",       # GET agents list = search operation
}

# Operations that are NOT rate limited (internal routes)
EXEMPT_ROUTES = {
    "/health",
    "/docs",
    "/redoc",
    "/openapi.json",
}


def _get_operation(path: str, method: str) -> str:
    """Map a request path+method to an operation name for rate limiting."""
    if "install" in path:
        return "install"
    if path.startswith("/api/agents") and method == "GET":
        return "search"
    if path.startswith("/api/agents") and method == "POST":
        return "upload"
    return "default"


def _get_client_id(request: Request) -> str:
    """Get the client identifier for rate limiting (user_id or IP)."""
    # Use authenticated user_id if available
    user_id = getattr(request.state, "user_id", None)
    if user_id:
        return f"user:{user_id}"

    # Fallback to IP address
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        return f"ip:{forwarded_for.split(',')[0].strip()}"

    return f"ip:{request.client.host}"


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Middleware that enforces rate limits per client+operation.
    Adds rate limit headers to all responses.
    """

    async def dispatch(self, request: Request, call_next):
        # Skip exempt routes
        if request.url.path in EXEMPT_ROUTES:
            return await call_next(request)

        # Skip OPTIONS preflight
        if request.method == "OPTIONS":
            return await call_next(request)

        # Get Redis client; skip rate limiting if Redis unavailable
        try:
            redis = await get_redis()
        except RuntimeError:
            logger.warning("Redis unavailable, skipping rate limiting")
            return await call_next(request)

        operation = _get_operation(request.url.path, request.method)
        client_id = _get_client_id(request)
        rate_limiter = RateLimiterService(redis)

        try:
            info = await rate_limiter.check(client_id, operation)

            # Process the request
            response = await call_next(request)

            # Add rate limit headers to response
            response.headers["X-RateLimit-Limit"] = str(info["limit"])
            response.headers["X-RateLimit-Remaining"] = str(info["remaining"])
            response.headers["X-RateLimit-Reset"] = str(info["reset_at"])

            return response

        except RateLimitExceeded as e:
            logger.warning(
                "Rate limit exceeded",
                client_id=client_id,
                operation=operation,
                path=request.url.path,
            )
            return JSONResponse(
                status_code=429,
                content={
                    "error": "Rate limit exceeded",
                    "detail": f"Too many requests. Retry after {e.retry_after} seconds.",
                    "code": "RATE_LIMIT_EXCEEDED",
                },
                headers={
                    "Retry-After": str(e.retry_after),
                    "X-RateLimit-Limit": str(e.limit),
                    "X-RateLimit-Remaining": "0",
                },
            )
