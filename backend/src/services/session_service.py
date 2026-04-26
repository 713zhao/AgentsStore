"""
User session management service
"""
import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete
from ..models import Session
from ..security.jwt_handler import create_access_token
from ..logging_config import logger


class SessionService:
    """Manages user session creation, validation, and revocation."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_session(self, user_id: uuid.UUID) -> tuple[str, datetime]:
        """
        Create a new session for a user.
        
        Returns:
            Tuple of (jwt_token, expiry_datetime)
        """
        token, expires_at = create_access_token(user_id)

        session = Session(
            user_id=user_id,
            token=token,
            expires_at=expires_at,
        )
        self.db.add(session)
        await self.db.commit()
        await self.db.refresh(session)

        logger.info("Session created", user_id=str(user_id), expires_at=str(expires_at))
        return token, expires_at

    async def validate_session(self, token: str) -> Optional[Session]:
        """
        Validate a session token.
        
        Returns:
            Session if valid, None if invalid/expired/revoked
        """
        result = await self.db.execute(
            select(Session).where(
                Session.token == token,
                Session.is_revoked == False,
                Session.expires_at > datetime.now(timezone.utc),
            )
        )
        session = result.scalar_one_or_none()
        return session

    async def revoke_session(self, token: str) -> bool:
        """
        Revoke a session by marking it as revoked.
        
        Returns:
            True if session was found and revoked
        """
        result = await self.db.execute(
            select(Session).where(Session.token == token)
        )
        session = result.scalar_one_or_none()

        if not session:
            return False

        session.is_revoked = True
        await self.db.commit()
        logger.info("Session revoked", user_id=str(session.user_id))
        return True

    async def revoke_all_user_sessions(self, user_id: uuid.UUID) -> int:
        """
        Revoke all active sessions for a user (e.g., on password change).
        
        Returns:
            Number of sessions revoked
        """
        result = await self.db.execute(
            select(Session).where(
                Session.user_id == user_id,
                Session.is_revoked == False,
            )
        )
        sessions = result.scalars().all()

        for session in sessions:
            session.is_revoked = True

        await self.db.commit()
        logger.info("All sessions revoked", user_id=str(user_id), count=len(sessions))
        return len(sessions)

    async def cleanup_expired_sessions(self) -> int:
        """
        Delete expired sessions from the database.
        Should be called periodically (e.g., daily background job).
        
        Returns:
            Number of sessions deleted
        """
        result = await self.db.execute(
            delete(Session).where(
                Session.expires_at < datetime.now(timezone.utc)
            ).returning(Session.id)
        )
        deleted_count = len(result.fetchall())
        await self.db.commit()
        logger.info("Expired sessions cleaned up", count=deleted_count)
        return deleted_count
