"""
Installation API endpoints (T057, T058) — Phase 5
POST /api/agents/{agent_id}/install           - trigger installation, get script URL
GET  /api/agents/{agent_id}/install/{install_id} - poll installation status
"""
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from ...database import get_db
from ...schemas import InstallRequest, InstallResponse, InstallStatusResponse, InstallCompleteRequest
from ...security.jwt_handler import decode_access_token
from ...services.installation_service import InstallationService

router = APIRouter()


def _require_user_id(request: Request) -> uuid.UUID:
    """Extract user_id from JWT bearer token; raise 401 if missing or invalid."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(auth.split(" ", 1)[1])
        sub = payload.get("sub")
        if not sub:
            raise ValueError("missing sub")
        return uuid.UUID(sub)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.post("/{agent_id}/install", response_model=InstallResponse)
async def create_installation(
    agent_id: uuid.UUID,
    body: InstallRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Trigger installation for an agent.  Returns installation_id and script_url
    that the client downloads and executes locally.  Requires authentication.
    """
    user_id = _require_user_id(request)
    service = InstallationService(db)
    result = await service.create_installation(agent_id, user_id, body.scope)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    return result


@router.get("/{agent_id}/install/{installation_id}", response_model=InstallStatusResponse)
async def get_installation_status(
    agent_id: uuid.UUID,
    installation_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Poll installation status.  Returns status, progress %, and any error message.
    Requires authentication.
    """
    _require_user_id(request)
    service = InstallationService(db)
    result = await service.get_installation_status(agent_id, installation_id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Installation not found",
        )
    return result


@router.patch("/{agent_id}/install/{installation_id}", response_model=InstallStatusResponse)
async def complete_installation(
    agent_id: uuid.UUID,
    installation_id: uuid.UUID,
    body: InstallCompleteRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Client-reported completion.  After the install script runs locally,
    the frontend calls this endpoint with status=success or status=failed
    so the server transitions the record out of 'pending'.
    Requires authentication.
    """
    _require_user_id(request)
    service = InstallationService(db)
    result = await service.update_installation_status(
        agent_id, installation_id, body.status, body.error_message
    )
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Installation not found",
        )
    return result
