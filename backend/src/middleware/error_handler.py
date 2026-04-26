"""
Standardized error handling middleware
"""
import re
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
import jwt
from ..logging_config import logger

_ANSI_ESCAPE = re.compile(r'\x1b\[[0-9;]*[mK]')


class ErrorHandlerMiddleware(BaseHTTPMiddleware):
    """
    Global error handling middleware that converts exceptions to
    standardized JSON error responses.
    """

    async def dispatch(self, request: Request, call_next):
        try:
            response = await call_next(request)
            return response

        except jwt.ExpiredSignatureError:
            logger.warning("Expired JWT token", path=request.url.path)
            return JSONResponse(
                status_code=401,
                content={"error": "Token expired", "code": "TOKEN_EXPIRED"},
            )

        except jwt.InvalidTokenError as e:
            logger.warning("Invalid JWT token", path=request.url.path, error=str(e))
            return JSONResponse(
                status_code=401,
                content={"error": "Invalid token", "code": "TOKEN_INVALID"},
            )

        except PermissionError as e:
            logger.warning("Permission denied", path=request.url.path, error=str(e))
            return JSONResponse(
                status_code=403,
                content={"error": "Permission denied", "detail": str(e), "code": "FORBIDDEN"},
            )

        except ValueError as e:
            logger.warning("Validation error", path=request.url.path, error=str(e))
            return JSONResponse(
                status_code=422,
                content={"error": "Validation error", "detail": str(e), "code": "VALIDATION_ERROR"},
            )

        except Exception as e:
            try:
                error_msg = _ANSI_ESCAPE.sub('', str(e)).encode('ascii', 'replace').decode('ascii')
                logger.error(
                    "Unhandled server error",
                    path=request.url.path,
                    method=request.method,
                    error=error_msg,
                )
            except Exception:
                pass  # Never let logging crash the error handler
            return JSONResponse(
                status_code=500,
                content={
                    "error": "Internal server error",
                    "code": "INTERNAL_ERROR",
                },
            )
