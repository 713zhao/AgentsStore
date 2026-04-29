"""
Test routes for debugging
"""
from fastapi import APIRouter

router = APIRouter()


@router.get("/test")
async def test_endpoint():
    """Simple test endpoint"""
    return {"message": "Hello from test route", "status": "ok"}
