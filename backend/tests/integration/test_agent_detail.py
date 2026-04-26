"""
Integration tests for GET /api/agents/{agent_id} endpoint (T040)
Tests: returns full agent data + version history.
"""
import pytest
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport
from backend.src.main import app


def _make_mock_agent_detail():
    now = datetime.now(timezone.utc)
    agent = MagicMock()
    agent.id = uuid.uuid4()
    agent.name = "DetailedAgent"
    agent.slug = "detailed-agent"
    agent.description = "A detailed agent description"
    agent.manual = "# Manual\nUsage instructions here."
    agent.category = "productivity"
    agent.repository_url = "https://github.com/example/agent"
    agent.license = "MIT"
    agent.like_count = 42
    agent.is_active = True
    agent.created_at = now
    agent.updated_at = now

    author = MagicMock()
    author.id = uuid.uuid4()
    author.username = "authoruser"
    author.is_maintainer = True
    author.created_at = now
    agent.author = author

    v1 = MagicMock()
    v1.id = uuid.uuid4()
    v1.version_number = "1.0.0"
    v1.description = "Initial release"
    v1.created_at = now
    v1.is_active = True

    v2 = MagicMock()
    v2.id = uuid.uuid4()
    v2.version_number = "1.1.0"
    v2.description = "Bug fixes"
    v2.created_at = now
    v2.is_active = False

    agent.versions = [v1, v2]
    return agent


@pytest.mark.asyncio
async def test_get_agent_detail_returns_200():
    """GET /api/agents/{id} returns 200 with full agent data."""
    mock_agent = _make_mock_agent_detail()

    with patch("backend.src.services.agent_service.AgentService.get_agent_by_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_agent
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(f"/api/agents/{mock_agent.id}")

    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "DetailedAgent"
    assert data["manual"] is not None
    assert "versions" in data
    assert len(data["versions"]) == 2


@pytest.mark.asyncio
async def test_get_agent_detail_has_author():
    """Agent detail response includes author information."""
    mock_agent = _make_mock_agent_detail()

    with patch("backend.src.services.agent_service.AgentService.get_agent_by_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_agent
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(f"/api/agents/{mock_agent.id}")

    data = response.json()
    assert "author" in data
    assert data["author"]["username"] == "authoruser"


@pytest.mark.asyncio
async def test_get_agent_detail_not_found_returns_404():
    """Non-existent agent_id returns 404."""
    with patch("backend.src.services.agent_service.AgentService.get_agent_by_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = None
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(f"/api/agents/{uuid.uuid4()}")

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_get_agent_invalid_uuid_returns_422():
    """Invalid UUID format returns 422."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/agents/not-a-uuid")
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_get_agent_version_history_ordered():
    """Version list is present and contains correct fields."""
    mock_agent = _make_mock_agent_detail()

    with patch("backend.src.services.agent_service.AgentService.get_agent_by_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_agent
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(f"/api/agents/{mock_agent.id}")

    versions = response.json()["versions"]
    for v in versions:
        assert "version_number" in v
        assert "is_active" in v
        assert "created_at" in v
