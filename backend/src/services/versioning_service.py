"""
Versioning service (T081).
Handles semantic version calculation and rollback logic for AgentVersions.
"""
import re
import uuid
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update

from ..models import AgentVersion
from ..logging_config import logger

_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
BUMP_TYPES = ("major", "minor", "patch")


class VersioningService:
    """Pure-static helpers + DB-backed rollback operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    # ------------------------------------------------------------------
    # Static / pure helpers
    # ------------------------------------------------------------------

    @staticmethod
    def bump_version(version: str, bump_type: str) -> str:
        """
        Increment a semantic version string.

        Args:
            version:   e.g. "1.2.3"
            bump_type: "major" | "minor" | "patch"

        Returns:
            New version string.

        Raises:
            ValueError: for invalid version or unknown bump_type.
        """
        if bump_type not in BUMP_TYPES:
            raise ValueError(f"bump_type must be one of {BUMP_TYPES}, got '{bump_type}'")

        m = _VERSION_RE.match(version)
        if not m:
            raise ValueError(f"Invalid version string: '{version}'")

        major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))

        if bump_type == "major":
            return f"{major + 1}.0.0"
        if bump_type == "minor":
            return f"{major}.{minor + 1}.0"
        # patch
        return f"{major}.{minor}.{patch + 1}"

    @staticmethod
    def next_patch_version(existing_versions: List[str]) -> str:
        """
        Given a list of existing version strings, return the next patch version.
        If the list is empty, return "1.0.0".
        """
        if not existing_versions:
            return "1.0.0"

        valid = []
        for v in existing_versions:
            m = _VERSION_RE.match(v)
            if m:
                valid.append((int(m.group(1)), int(m.group(2)), int(m.group(3))))

        if not valid:
            return "1.0.0"

        latest = max(valid)
        return f"{latest[0]}.{latest[1]}.{latest[2] + 1}"

    # ------------------------------------------------------------------
    # DB operations
    # ------------------------------------------------------------------

    async def rollback_to_version(
        self,
        agent_id: uuid.UUID,
        version_number: str,
    ) -> Optional[AgentVersion]:
        """
        Set the specified version as active and deactivate all others.

        Returns the target AgentVersion, or None if not found.
        """
        # Find target version
        result = await self.db.execute(
            select(AgentVersion).where(
                AgentVersion.agent_id == agent_id,
                AgentVersion.version_number == version_number,
            )
        )
        target = result.scalar_one_or_none()
        if not target:
            return None

        # Deactivate all versions for this agent
        await self.db.execute(
            update(AgentVersion)
            .where(AgentVersion.agent_id == agent_id)
            .values(is_active=False)
        )

        # Activate the target
        target.is_active = True
        await self.db.commit()
        await self.db.refresh(target)

        logger.info(
            "Agent rolled back to version",
            agent_id=str(agent_id),
            version=version_number,
        )
        return target

    async def list_versions(
        self,
        agent_id: uuid.UUID,
        page: int = 1,
        limit: int = 20,
    ) -> dict:
        """Return paginated list of agent versions, newest first."""
        limit = min(limit, 100)
        offset = (page - 1) * limit

        total_result = await self.db.execute(
            select(AgentVersion).where(AgentVersion.agent_id == agent_id)
        )
        all_versions = total_result.scalars().all()
        total = len(all_versions)

        page_result = await self.db.execute(
            select(AgentVersion)
            .where(AgentVersion.agent_id == agent_id)
            .order_by(AgentVersion.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        versions = page_result.scalars().all()

        return {
            "versions": versions,
            "total": total,
            "page": page,
            "limit": limit,
        }
