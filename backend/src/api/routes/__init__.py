"""
API Routes Package - Blueprint for all API endpoints
"""
from fastapi import APIRouter

# Create sub-routers for each domain
# These will be populated in Phase 3-5 implementation
auth_router = APIRouter(prefix="/auth", tags=["Authentication"])
agents_router = APIRouter(prefix="/agents", tags=["Agents"])
users_router = APIRouter(prefix="/users", tags=["Users"])
installation_router = APIRouter(prefix="/agents", tags=["Installation"])

# Main API router that aggregates all sub-routers
api_router = APIRouter(prefix="/api")


def include_routes():
    """
    Register all sub-routers.
    Called from main.py during app startup.
    """
    # Test route (for debugging)
    try:
        from .test import router as test_routes
        api_router.include_router(test_routes, prefix="/test", tags=["Test"])
    except ImportError as e:
        print(f"Failed to import test routes: {e}")
        pass
    
    # Import route modules (will be created in Phase 3-5)
    try:
        from .auth import router as auth_routes
        api_router.include_router(auth_routes, prefix="/auth", tags=["Authentication"])
    except ImportError as e:
        print(f"Failed to import auth routes: {e}")
        pass  # Route not implemented yet

    try:
        from .agents import router as agents_routes
        api_router.include_router(agents_routes, prefix="/agents", tags=["Agents"])
    except ImportError as e:
        print(f"Failed to import agents routes: {e}")
        pass

    try:
        from .users import router as users_routes
        api_router.include_router(users_routes, prefix="/users", tags=["Users"])
    except ImportError:
        pass

    try:
        from .installation import router as install_routes
        api_router.include_router(install_routes, prefix="/agents", tags=["Installation"])
    except ImportError:
        pass

    try:
        from .interactions import router as interaction_routes
        api_router.include_router(interaction_routes, prefix="/agents", tags=["Interactions"])
    except ImportError:
        pass

    try:
        from .users import router as users_routes
        api_router.include_router(users_routes, prefix="/users", tags=["Users"])
    except ImportError:
        pass
