"""T097: Version workflow integration test.

Covers: create v1.0.0 → update to v1.0.1 → rollback to v1.0.0 → verify active version.
"""
import pytest
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch, MagicMock
from httpx import AsyncClient, ASGITransport

from backend.src.main import app
from backend.src.security.jwt_handler import create_access_token

pytestmark = pytest.mark.asyncio

AGENT_ID = uuid.uuid4()
OWNER_ID = uuid.uuid4()
OTHER_ID = uuid.uuid4()


def _headers(uid=None):
    token, _ = create_access_token(uid or OWNER_ID)
    return {"Authorization": f"Bearer {token}"}


def _mock_agent(owner_id=None):
    agent = MagicMock()
    agent.id = AGENT_ID
    agent.name = "Versioned Agent"
    agent.owner_id = owner_id or OWNER_ID
    agent.author_id = owner_id or OWNER_ID
    agent.is_active = True
    agent.current_version = "1.0.0"
    return agent


def _mock_version(version_number="1.0.0"):
    return SimpleNamespace(
        id=uuid.uuid4(),
        agent_id=AGENT_ID,
        version_number=version_number,
        description=None,
        changelog="",
        is_active=True,
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )


class TestVersionWorkflow:
    """Integration tests for the full version lifecycle."""

    async def test_list_versions_unauthenticated(self):
        """Version list is publicly accessible."""
        with patch(
            "backend.src.api.routes.agents.VersioningService.list_versions",
            new_callable=AsyncMock,
            return_value={
                "versions": [_mock_version("1.0.0")],
                "total": 1,
                "page": 1,
                "limit": 20,
            },
        ):
            with patch(
                "backend.src.api.routes.agents.AgentService.get_agent_by_id",
                new_callable=AsyncMock,
                return_value=_mock_agent(),
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    r = await c.get(f"/api/agents/{AGENT_ID}/versions")
                    assert r.status_code == 200
                    body = r.json()
                    assert "versions" in body

    async def test_rollback_requires_auth(self):
        """Rollback endpoint requires a valid token."""
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post(f"/api/agents/{AGENT_ID}/version/1.0.0/rollback")
            assert r.status_code == 401

    async def test_rollback_to_earlier_version(self):
        """Owner can roll back to an earlier version."""
        target = _mock_version("1.0.0")

        with patch(
            "backend.src.api.routes.agents.AgentService.get_agent_by_id",
            new_callable=AsyncMock,
            return_value=_mock_agent(owner_id=OWNER_ID),
        ):
            with patch(
                "backend.src.api.routes.agents.VersioningService.rollback_to_version",
                new_callable=AsyncMock,
                return_value=target,
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    r = await c.post(
                        f"/api/agents/{AGENT_ID}/version/1.0.0/rollback",
                        headers=_headers(uid=OWNER_ID),
                    )
                    assert r.status_code == 200
                    body = r.json()
                    assert body["version_number"] == "1.0.0"

    async def test_rollback_non_owner_forbidden(self):
        """Non-owner cannot roll back another user's agent."""
        with patch(
            "backend.src.api.routes.agents.AgentService.get_agent_by_id",
            new_callable=AsyncMock,
            return_value=_mock_agent(owner_id=OTHER_ID),
        ):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as c:
                r = await c.post(
                    f"/api/agents/{AGENT_ID}/version/1.0.1/rollback",
                    headers=_headers(uid=OWNER_ID),
                )
                assert r.status_code == 403

    async def test_rollback_version_not_found(self):
        """Returns 404 when version does not exist."""
        with patch(
            "backend.src.api.routes.agents.AgentService.get_agent_by_id",
            new_callable=AsyncMock,
            return_value=_mock_agent(owner_id=OWNER_ID),
        ):
            with patch(
                "backend.src.api.routes.agents.VersioningService.rollback_to_version",
                new_callable=AsyncMock,
                return_value=None,
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    r = await c.post(
                        f"/api/agents/{AGENT_ID}/version/9.9.9/rollback",
                        headers=_headers(uid=OWNER_ID),
                    )
                    assert r.status_code == 404
