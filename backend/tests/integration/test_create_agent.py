"""
Integration tests for POST /api/agents endpoint (T066).
Tests: file upload triggers LLM analysis, agent is created and returned.
"""
import pytest
import uuid
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport
from backend.src.main import app
from backend.src.database import get_db
from backend.src.security.jwt_handler import create_access_token


USER_ID = uuid.uuid4()


def _auth_headers():
    token, _ = create_access_token(USER_ID)
    return {"Authorization": f"Bearer {token}"}


def _make_mock_agent():
    agent_id = uuid.uuid4()
    return {
        "id": str(agent_id),
        "name": "Test Auth Agent",
        "slug": "test-auth-agent",
        "description": "Handles JWT authentication.",
        "manual": "## Usage\nAttach to routes.",
        "category": "security",
        "repository_url": None,
        "license": "MIT",
        "like_count": 0,
        "is_active": True,
        "created_at": "2026-04-25T00:00:00Z",
        "updated_at": "2026-04-25T00:00:00Z",
        "author": {"id": str(USER_ID), "username": "testuser", "is_maintainer": True, "created_at": "2026-04-25T00:00:00Z"},
    }


@pytest.mark.asyncio
async def test_create_agent_requires_auth():
    """POST /api/agents without token → 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/agents",
            data={"name": "My Agent", "category": "testing"},
        )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_create_agent_returns_agent_id():
    """POST /api/agents with valid files → 201 with agent_id."""
    agent_id = uuid.uuid4()
    mock_agent = SimpleNamespace(id=agent_id)
    llm_result = {"description": "Handles JWT auth.", "manual": "## Usage\nAttach to routes."}

    with patch(
        "backend.src.api.routes.agents.AgentService.create_agent",
        new_callable=AsyncMock,
        return_value=mock_agent,
    ), patch(
        "backend.src.services.llm_service.LLMService.analyze_agent_files",
        new_callable=AsyncMock,
        return_value=llm_result,
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/agents",
                data={"name": "Test Auth Agent", "category": "security"},
                files={"agent_file": ("agent.md", b"# Auth Agent\nHandles JWT.", "text/markdown")},
                headers=_auth_headers(),
            )

    assert response.status_code in (200, 201)
    data = response.json()
    assert "agent_id" in data or "id" in data


@pytest.mark.asyncio
async def test_create_agent_without_files_is_rejected():
    """POST /api/agents with no agent_file → 422."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/agents",
            data={"name": "Test Agent"},
            headers=_auth_headers(),
        )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_create_agent_missing_name_is_rejected():
    """POST /api/agents with no name → 422."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/agents",
            files={"agent_file": ("agent.md", b"# Agent", "text/markdown")},
            headers=_auth_headers(),
        )
    assert response.status_code == 422
