"""T098-T099: Performance test stubs.

These tests document load targets and provide lightweight smoke checks.
Full load testing (1000+ concurrent users) should be run with a dedicated
load-testing tool such as Locust or k6 against a staging environment.
"""
import time
import pytest
import uuid
import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport

from backend.src.main import app

pytestmark = pytest.mark.asyncio

# --- Performance targets (§ VI of the spec) ----------------------------------
HOME_PAGE_MAX_SECONDS = 2.0   # T098: home page < 2 seconds
SEARCH_MAX_SECONDS = 1.0      # search endpoint < 1 second


def _make_mock_agent():
    now = datetime.now(timezone.utc)
    agent = MagicMock()
    agent.id = uuid.uuid4()
    agent.name = "Agent"
    agent.slug = "agent"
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
    author.username = "author"
    author.is_maintainer = False
    author.created_at = now
    agent.author = author
    agent.versions = []
    return agent


class TestPerformanceTargets:
    """T098: Timing assertions against the mocked API endpoints."""

    async def test_agent_list_response_time_target(self):
        """Agent listing endpoint responds within the performance target."""
        mock_agents = [_make_mock_agent() for _ in range(20)]

        with patch(
            "backend.src.services.agent_service.AgentService.list_agents",
            new_callable=AsyncMock,
            return_value={"agents": mock_agents, "total": 1000, "page": 1, "limit": 20},
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                start = time.perf_counter()
                r = await c.get("/api/agents")
                elapsed = time.perf_counter() - start

        assert r.status_code == 200
        assert elapsed < HOME_PAGE_MAX_SECONDS, (
            f"Agent list took {elapsed:.3f}s, target {HOME_PAGE_MAX_SECONDS}s"
        )

    async def test_search_response_time_target(self):
        """Search endpoint responds within the performance target."""
        with patch(
            "backend.src.services.agent_service.AgentService.list_agents",
            new_callable=AsyncMock,
            return_value={"agents": [], "total": 0, "page": 1, "limit": 20},
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                start = time.perf_counter()
                r = await c.get("/api/agents?q=productivity")
                elapsed = time.perf_counter() - start

        assert r.status_code == 200
        assert elapsed < SEARCH_MAX_SECONDS, (
            f"Search took {elapsed:.3f}s, target {SEARCH_MAX_SECONDS}s"
        )

    async def test_concurrent_requests_stability(self):
        """T099: 10 concurrent requests — no race conditions or errors."""
        with patch(
            "backend.src.services.agent_service.AgentService.list_agents",
            new_callable=AsyncMock,
            return_value={"agents": [], "total": 0, "page": 1, "limit": 20},
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                tasks = [c.get("/api/agents") for _ in range(10)]
                responses = await asyncio.gather(*tasks)

        statuses = [r.status_code for r in responses]
        assert all(s == 200 for s in statuses), f"Not all requests succeeded: {statuses}"
