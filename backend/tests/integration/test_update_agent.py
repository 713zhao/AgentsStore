"""
Integration tests for PUT/DELETE /api/agents/{agent_id} (T067).
Tests: update a version, ownership checks, soft-delete.
"""
import pytest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport
from backend.src.main import app
from backend.src.security.jwt_handler import create_access_token


AUTHOR_ID = uuid.uuid4()
OTHER_USER_ID = uuid.uuid4()
AGENT_ID = uuid.uuid4()


def _auth_headers(user_id=None):
    token, _ = create_access_token(user_id or AUTHOR_ID)
    return {"Authorization": f"Bearer {token}"}


def _make_mock_agent(author_id=None):
    return {
        "id": str(AGENT_ID),
        "name": "Auth Agent",
        "slug": "auth-agent",
        "description": "JWT auth handler",
        "manual": "## Manual",
        "category": "security",
        "repository_url": None,
        "license": "MIT",
        "like_count": 0,
        "is_active": True,
        "created_at": "2026-04-25T00:00:00Z",
        "updated_at": "2026-04-25T00:00:00Z",
        "author": {
            "id": str(author_id or AUTHOR_ID),
            "username": "authoruser",
            "is_maintainer": True,
            "created_at": "2026-04-25T00:00:00Z",
        },
    }


@pytest.mark.asyncio
async def test_update_agent_requires_auth():
    """PUT /api/agents/{id} without token → 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.put(
            f"/api/agents/{AGENT_ID}",
            json={"name": "Updated Agent"},
        )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_update_agent_not_found():
    """PUT /api/agents/{id} for nonexistent agent → 404."""
    with patch(
        "backend.src.api.routes.agents.AgentService.get_agent_by_id",
        new_callable=AsyncMock,
        return_value=None,
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.put(
                f"/api/agents/{uuid.uuid4()}",
                json={"name": "Updated"},
                headers=_auth_headers(),
            )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_update_agent_wrong_owner_is_forbidden():
    """PUT /api/agents/{id} by non-author → 403."""
    mock_agent = _make_mock_agent(author_id=AUTHOR_ID)
    with patch(
        "backend.src.api.routes.agents.AgentService.get_agent_by_id",
        new_callable=AsyncMock,
        return_value=mock_agent,
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.put(
                f"/api/agents/{AGENT_ID}",
                json={"name": "Updated"},
                headers=_auth_headers(user_id=OTHER_USER_ID),  # different user
            )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_delete_agent_requires_auth():
    """DELETE /api/agents/{id} without token → 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.delete(f"/api/agents/{AGENT_ID}")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_delete_agent_not_found():
    """DELETE /api/agents/{id} for nonexistent agent → 404."""
    with patch(
        "backend.src.api.routes.agents.AgentService.get_agent_by_id",
        new_callable=AsyncMock,
        return_value=None,
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.delete(
                f"/api/agents/{uuid.uuid4()}",
                headers=_auth_headers(),
            )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_delete_agent_wrong_owner_is_forbidden():
    """DELETE /api/agents/{id} by non-author → 403."""
    mock_agent = _make_mock_agent(author_id=AUTHOR_ID)
    with patch(
        "backend.src.api.routes.agents.AgentService.get_agent_by_id",
        new_callable=AsyncMock,
        return_value=mock_agent,
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.delete(
                f"/api/agents/{AGENT_ID}",
                headers=_auth_headers(user_id=OTHER_USER_ID),
            )
    assert response.status_code == 403
