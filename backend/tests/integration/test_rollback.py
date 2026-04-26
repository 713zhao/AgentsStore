"""
Integration tests for rollback endpoint (T080).
Tests: POST /api/agents/{agent_id}/version/{version}/rollback
"""
import pytest
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from httpx import AsyncClient, ASGITransport
from backend.src.main import app
from backend.src.security.jwt_handler import create_access_token

AUTHOR_ID = uuid.uuid4()
OTHER_ID   = uuid.uuid4()
AGENT_ID   = uuid.uuid4()


def _headers(uid=None):
    token, _ = create_access_token(uid or AUTHOR_ID)
    return {"Authorization": f"Bearer {token}"}


def _mock_agent(author_id=None):
    return SimpleNamespace(
        id=AGENT_ID,
        author_id=author_id or AUTHOR_ID,
        name="TestAgent",
        is_active=True,
    )


@pytest.mark.asyncio
async def test_rollback_requires_auth():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post(f"/api/agents/{AGENT_ID}/version/1.0.0/rollback")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_rollback_not_found():
    with patch(
        "backend.src.api.routes.agents.AgentService.get_agent_by_id",
        new_callable=AsyncMock, return_value=None,
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post(
                f"/api/agents/{uuid.uuid4()}/version/1.0.0/rollback",
                headers=_headers(),
            )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_rollback_forbidden_for_non_author():
    with patch(
        "backend.src.api.routes.agents.AgentService.get_agent_by_id",
        new_callable=AsyncMock, return_value=_mock_agent(author_id=AUTHOR_ID),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post(
                f"/api/agents/{AGENT_ID}/version/1.0.0/rollback",
                headers=_headers(uid=OTHER_ID),
            )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_rollback_success():
    mock_version = SimpleNamespace(
        id=uuid.uuid4(),
        agent_id=AGENT_ID,
        version_number="1.0.0",
        description=None,
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        is_active=True,
    )
    with patch(
        "backend.src.api.routes.agents.AgentService.get_agent_by_id",
        new_callable=AsyncMock, return_value=_mock_agent(),
    ), patch(
        "backend.src.api.routes.agents.VersioningService.rollback_to_version",
        new_callable=AsyncMock, return_value=mock_version,
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post(
                f"/api/agents/{AGENT_ID}/version/1.0.0/rollback",
                headers=_headers(),
            )
    assert r.status_code == 200
    assert r.json()["version_number"] == "1.0.0"
