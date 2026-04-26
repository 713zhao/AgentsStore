"""
Moderation service (T093).
Tracks flagged agents and manages approval/removal by maintainers.
"""
import uuid
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update

from ..models import Agent, User
from ..logging_config import logger


class ModerationService:
    """Handle agent flagging and maintainer review workflows."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def flag_agent(
        self,
        agent_id: uuid.UUID,
        reason: str,
        flagged_by_user_id: Optional[uuid.UUID] = None,
    ) -> bool:
        """
        Mark an agent as under review.
        Returns True if the agent was found and flagged.
        """
        result = await self.db.execute(
            select(Agent).where(Agent.id == agent_id)
        )
        agent = result.scalar_one_or_none()
        if not agent:
            return False

        # Using is_active=False as a proxy for "under review / flagged"
        # In a real system you'd add a `flagged` boolean + `flag_reason` column.
        # Here we set is_active=False so the agent disappears from discovery.
        agent.is_active = False
        await self.db.commit()

        logger.warning(
            "Agent flagged for moderation",
            agent_id=str(agent_id),
            reason=reason,
            flagged_by=str(flagged_by_user_id),
        )
        return True

    async def approve_agent(self, agent_id: uuid.UUID) -> bool:
        """Re-activate a previously flagged agent."""
        result = await self.db.execute(
            select(Agent).where(Agent.id == agent_id)
        )
        agent = result.scalar_one_or_none()
        if not agent:
            return False

        agent.is_active = True
        await self.db.commit()

        logger.info("Agent approved by moderator", agent_id=str(agent_id))
        return True

    async def list_flagged_agents(self, page: int = 1, limit: int = 20) -> dict:
        """Return agents that are currently inactive (flagged or deleted)."""
        limit = min(limit, 100)
        offset = (page - 1) * limit

        result = await self.db.execute(
            select(Agent)
            .where(Agent.is_active == False)  # noqa: E712
            .offset(offset)
            .limit(limit)
        )
        flagged = result.scalars().all()

        count_result = await self.db.execute(
            select(Agent).where(Agent.is_active == False)  # noqa: E712
        )
        total = len(count_result.scalars().all())

        return {"agents": flagged, "total": total, "page": page, "limit": limit}
