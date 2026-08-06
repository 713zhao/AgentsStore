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
        print("[Routes] ✓ Test routes registered")
    except ImportError as e:
        print(f"[Routes] ✗ Failed to import test routes: {e}")
    
    # Import auth routes
    try:
        from .auth import router as auth_routes
        api_router.include_router(auth_routes, prefix="/auth", tags=["Authentication"])
        print("[Routes] ✓ Auth routes registered")
    except Exception as e:
        print(f"[Routes] ✗ Failed to import auth routes: {e}")
        import traceback
        traceback.print_exc()

    # Import agents routes
    try:
        from .agents import router as agents_routes
        api_router.include_router(agents_routes, prefix="/agents", tags=["Agents"])
        print("[Routes] ✓ Agents routes registered")
    except ImportError as e:
        print(f"[Routes] ✗ Failed to import agents routes: {e}")

    # Import catalog routes
    try:
        from .catalog import router as catalog_routes
        api_router.include_router(catalog_routes, prefix="/catalog", tags=["Catalog"])
        print("[Routes] ✓ Catalog routes registered")
    except ImportError as e:
        print(f"[Routes] ✗ Failed to import catalog routes: {e}")

    # Import users routes
    try:
        from .users import router as users_routes
        api_router.include_router(users_routes, prefix="/users", tags=["Users"])
        print("[Routes] ✓ Users routes registered")
    except ImportError as e:
        print(f"[Routes] ✗ Failed to import users routes: {e}")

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

    # Import extension version-check routes (used by the AAP VS Code extension
    # to detect updates and by the store's "Download Extension" download flow)
    try:
        from .extension import router as extension_routes
        api_router.include_router(extension_routes, tags=["Extension"])
        print("[Routes] ✓ Extension routes registered")
    except ImportError as e:
        print(f"[Routes] ✗ Failed to import extension routes: {e}")

    # Import agent usage stats routes (reported by the AAP extension; backs
    # the store's Statistics page)
    try:
        from .agent_usage import router as agent_usage_routes
        api_router.include_router(agent_usage_routes, prefix="/agent-usage", tags=["Statistics"])
        print("[Routes] ✓ Agent usage routes registered")
    except Exception as e:
        print(f"[Routes] ✗ Failed to import agent usage routes: {e}")
        import traceback
        traceback.print_exc()