"""
Integration tests for GET /api/agents endpoint (T039)
Tests: pagination, search, filters, response schema.
"""
import pytest
import uuid
from types import SimpleNamespace
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport
from backend.src.main import app
from backend.src.database import get_db


def _make_mock_agent(name="TestAgent", category="productivity", like_count=5):
    """Build a MagicMock that looks like an Agent ORM row."""
    now = datetime.now(timezone.utc)
    agent = MagicMock()
    agent.id = uuid.uuid4()
    agent.name = name
    agent.slug = name.lower().replace(" ", "-")
    agent.description = f"Description for {name}"
    agent.manual = None
    agent.category = category
    agent.repository_url = "https://github.com/example/agent"
    agent.license = "MIT"
    agent.like_count = like_count
    agent.is_active = True
    agent.created_at = now
    agent.updated_at = now
    author = MagicMock()
    author.id = uuid.uuid4()
    author.username = "testauthor"
    author.is_maintainer = True
    author.created_at = now
    agent.author = author
    agent.versions = []
    return agent


@pytest.mark.asyncio
async def test_list_agents_returns_200():
    """GET /api/agents returns 200 with correct schema."""
    mock_agent = _make_mock_agent()

    with patch("backend.src.services.agent_service.AgentService.list_agents", new_callable=AsyncMock) as mock_list:
        mock_list.return_value = {
            "agents": [mock_agent],
            "total": 1,
            "page": 1,
            "limit": 20,
        }
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/agents")

    assert response.status_code == 200
    data = response.json()
    assert "agents" in data
    assert "total" in data
    assert "page" in data
    assert "limit" in data
    assert data["total"] == 1


@pytest.mark.asyncio
async def test_list_agents_empty_returns_zero():
    """Returns empty list with total=0 when no agents exist."""
    with patch("backend.src.services.agent_service.AgentService.list_agents", new_callable=AsyncMock) as mock_list:
        mock_list.return_value = {"agents": [], "total": 0, "page": 1, "limit": 20}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/agents")

    assert response.status_code == 200
    assert response.json()["total"] == 0
    assert response.json()["agents"] == []


@pytest.mark.asyncio
async def test_list_agents_search_param_passed():
    """Search query param is forwarded to AgentService."""
    with patch("backend.src.services.agent_service.AgentService.list_agents", new_callable=AsyncMock) as mock_list:
        mock_list.return_value = {"agents": [], "total": 0, "page": 1, "limit": 20}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/agents?search=auth&category=productivity&sort=popular")

    assert response.status_code == 200
    mock_list.assert_called_once()
    call_kwargs = mock_list.call_args.kwargs
    assert call_kwargs["search"] == "auth"
    assert call_kwargs["category"] == "productivity"
    assert call_kwargs["sort"] == "popular"


@pytest.mark.asyncio
async def test_list_agents_invalid_sort_returns_422():
    """Invalid sort value → 422 Unprocessable Entity."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/agents?sort=invalid")
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_list_agents_page_must_be_positive():
    """page < 1 → 422."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/agents?page=0")
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_list_agents_limit_max_100():
    """limit > 100 → 422."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/agents?limit=200")
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_list_agents_author_param_passed():
    """author query param is forwarded to AgentService."""
    with patch("backend.src.services.agent_service.AgentService.list_agents", new_callable=AsyncMock) as mock_list:
        mock_list.return_value = {"agents": [], "total": 0, "page": 1, "limit": 20}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/agents?author=alice")

    assert response.status_code == 200
    call_kwargs = mock_list.call_args.kwargs
    assert call_kwargs["author"] == "alice"


@pytest.mark.asyncio
async def test_list_agents_installed_false_not_filtered():
    """installed=false does not apply user filter (no auth token)."""
    with patch("backend.src.services.agent_service.AgentService.list_agents", new_callable=AsyncMock) as mock_list:
        mock_list.return_value = {"agents": [], "total": 0, "page": 1, "limit": 20}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/agents?installed=false")

    assert response.status_code == 200
    call_kwargs = mock_list.call_args.kwargs
    assert call_kwargs["installed_by_user_id"] is None


@pytest.mark.asyncio
async def test_list_agents_installed_true_without_token_passes_none():
    """installed=true without auth token → installed_by_user_id=None (no results filtered)."""
    with patch("backend.src.services.agent_service.AgentService.list_agents", new_callable=AsyncMock) as mock_list:
        mock_list.return_value = {"agents": [], "total": 0, "page": 1, "limit": 20}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/agents?installed=true")

    assert response.status_code == 200
    call_kwargs = mock_list.call_args.kwargs
    assert call_kwargs["installed_by_user_id"] is None
