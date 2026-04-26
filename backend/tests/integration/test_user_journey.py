"""T095: Complete user journey integration test.

Covers the full anonymous → authenticated user journey.
Uses JWT tokens directly (no live DB required).
"""
import io
import pytest
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport

from backend.src.main import app
from backend.src.security.jwt_handler import create_access_token

pytestmark = pytest.mark.asyncio

USER_ID = uuid.uuid4()


def _headers():
    token, _ = create_access_token(USER_ID)
    return {"Authorization": f"Bearer {token}"}


def _make_mock_agent(name="Test Agent"):
    now = datetime.now(timezone.utc)
    agent = MagicMock()
    agent.id = uuid.uuid4()
    agent.name = name
    agent.slug = name.lower().replace(" ", "-")
    agent.description = "A test agent"
    agent.manual = None
    agent.category = "testing"
    agent.repository_url = None
    agent.license = "MIT"
    agent.like_count = 0
    agent.is_active = True
    agent.created_at = now
    agent.updated_at = now
    author = MagicMock()
    author.id = uuid.uuid4()
    author.username = "testauthor"
    author.is_maintainer = False
    author.created_at = now
    agent.author = author
    agent.versions = []
    return agent


class TestUserJourney:
    """End-to-end test covering the anonymous → authenticated user journey."""

    async def test_browse_agents_unauthenticated(self):
        """Anonymous users can browse the agent list."""
        with patch(
            "backend.src.services.agent_service.AgentService.list_agents",
            new_callable=AsyncMock,
            return_value={"agents": [], "total": 0, "page": 1, "limit": 20},
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                r = await c.get("/api/agents")
                assert r.status_code == 200
                body = r.json()
                assert "agents" in body
                assert "total" in body

    async def test_search_agents_unauthenticated(self):
        """Anonymous users can search agents."""
        with patch(
            "backend.src.services.agent_service.AgentService.list_agents",
            new_callable=AsyncMock,
            return_value={"agents": [], "total": 0, "page": 1, "limit": 20},
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                r = await c.get("/api/agents?q=test")
                assert r.status_code == 200

    async def test_auth_register_endpoint_rejects_invalid_payload(self):
        """Registration endpoint rejects missing required fields with 422."""
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post("/api/auth/register", json={})
            assert r.status_code == 422

    async def test_auth_login_endpoint_exists(self):
        """Login endpoint is reachable (returns an error response for invalid input)."""
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post("/api/auth/login", json={})
            assert r.status_code in (400, 401, 422)

    async def test_install_agent_requires_auth(self):
        """Install endpoint requires authentication."""
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post("/api/agents/nonexistent-id/install", json={"scope": "global"})
            assert r.status_code == 401

    async def test_authenticated_user_can_browse(self):
        """Authenticated user receives the agent listing."""
        mock_agent = _make_mock_agent()
        with patch(
            "backend.src.services.agent_service.AgentService.list_agents",
            new_callable=AsyncMock,
            return_value={"agents": [mock_agent], "total": 1, "page": 1, "limit": 20},
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                r = await c.get("/api/agents", headers=_headers())
                assert r.status_code == 200
                body = r.json()
                assert body["total"] == 1
