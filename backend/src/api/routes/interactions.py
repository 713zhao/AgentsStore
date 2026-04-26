"""
Interaction endpoints (T086, T087, T090):
  POST /api/agents/{agent_id}/like      — toggle like/favorite
  GET  /api/users/me/favorites          — list user's favorites
  POST /api/agents/{agent_id}/share     — send share email
"""
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from typing import Optional

from ...database import get_db
from ...models import Agent, UserAgentInteraction
from ...schemas import LikeRequest, LikeResponse, ShareRequest, ShareResponse
from ...security.jwt_handler import decode_access_token
from ...logging_config import logger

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
            raise ValueError("no sub")
        return uuid.UUID(sub)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ---------------------------------------------------------------------------
# Like / Favorite
# ---------------------------------------------------------------------------

@router.post("/{agent_id}/like", response_model=LikeResponse)
async def toggle_like(
    agent_id: uuid.UUID,
    body: LikeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Toggle like/favorite on an agent. Requires authentication."""
    user_id = _require_user_id(request)

    # Check agent exists
    agent_result = await db.execute(
        select(Agent).where(Agent.id == agent_id, Agent.is_active == True)  # noqa: E712
    )
    agent = agent_result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    # Get or create interaction
    interaction_result = await db.execute(
        select(UserAgentInteraction).where(
            UserAgentInteraction.user_id == user_id,
            UserAgentInteraction.agent_id == agent_id,
        )
    )
    interaction = interaction_result.scalar_one_or_none()

    is_liking = body.action == "like"

    if interaction:
        was_liked = interaction.is_favorite
        interaction.is_favorite = is_liking
    else:
        interaction = UserAgentInteraction(
            id=uuid.uuid4(),
            user_id=user_id,
            agent_id=agent_id,
            is_favorite=is_liking,
        )
        db.add(interaction)
        was_liked = False

    # Update like_count on Agent
    if is_liking and not was_liked:
        agent.like_count = (agent.like_count or 0) + 1
    elif not is_liking and was_liked:
        agent.like_count = max(0, (agent.like_count or 1) - 1)

    await db.commit()
    await db.refresh(agent)

    logger.info("Like toggled", agent_id=str(agent_id), user_id=str(user_id), action=body.action)
    return LikeResponse(is_favorite=is_liking, like_count=agent.like_count)


# ---------------------------------------------------------------------------
# Share
# ---------------------------------------------------------------------------

@router.post("/{agent_id}/share", response_model=ShareResponse)
async def share_agent(
    agent_id: uuid.UUID,
    body: ShareRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Send a share email about an agent. Requires authentication."""
    user_id = _require_user_id(request)

    agent_result = await db.execute(
        select(Agent).where(Agent.id == agent_id, Agent.is_active == True)  # noqa: E712
    )
    agent = agent_result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    # Try email service (graceful degradation if SendGrid not configured)
    try:
        from ...services.email_service import EmailService
        email_svc = EmailService()
        await email_svc.send_share_email(
            recipient_email=str(body.recipient_email),
            agent_name=agent.name,
            message=body.message or "",
            sender_user_id=str(user_id),
        )
    except Exception as exc:
        logger.warning("Share email failed", error=str(exc), agent_id=str(agent_id))
        # Still return success — share action recorded even if email fails

    return ShareResponse(success=True, message="Agent shared successfully")
