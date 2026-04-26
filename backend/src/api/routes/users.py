"""
User endpoints (T087):
  GET /api/users/me/favorites  — list the authenticated user's liked agents
"""
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ...database import get_db
from ...models import Agent, UserAgentInteraction
from ...schemas import AgentListResponse
from ...security.jwt_handler import decode_access_token

router = APIRouter()


def _require_user_id(request: Request) -> uuid.UUID:
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(auth.split(" ", 1)[1])
        sub = payload.get("sub")
        if not sub:
            raise ValueError
        return uuid.UUID(sub)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.get("/me/favorites", response_model=AgentListResponse)
async def get_my_favorites(
    request: Request,
    page: int = 1,
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
):
    """Return the current user's favorite/liked agents."""
    user_id = _require_user_id(request)

    liked_agent_ids_result = await db.execute(
        select(UserAgentInteraction.agent_id).where(
            UserAgentInteraction.user_id == user_id,
            UserAgentInteraction.is_favorite == True,  # noqa: E712
        )
    )
    liked_ids = [row[0] for row in liked_agent_ids_result.fetchall()]

    if not liked_ids:
        return AgentListResponse(agents=[], total=0, page=page, limit=limit)

    limit = min(limit, 100)
    offset = (page - 1) * limit

    result = await db.execute(
        select(Agent)
        .where(Agent.id.in_(liked_ids), Agent.is_active == True)  # noqa: E712
        .options(selectinload(Agent.author))
        .offset(offset)
        .limit(limit)
    )
    agents = result.scalars().all()

    return AgentListResponse(agents=list(agents), total=len(liked_ids), page=page, limit=limit)
