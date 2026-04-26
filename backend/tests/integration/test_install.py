"""
Integration tests for POST /api/agents/{agent_id}/install endpoint (T052).
Verifies: returns installation_id + script_url, auth required, invalid scope rejected.
"""
import pytest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport
from backend.src.main import app
from backend.src.database import get_db
from backend.src.security.jwt_handler import create_access_token


AGENT_ID = uuid.uuid4()
USER_ID = uuid.uuid4()


def _auth_headers():
    token, _ = create_access_token(USER_ID)
    return {"Authorization": f"Bearer {token}"}


def _make_mock_install_result():
    return {
        "installation_id": str(uuid.uuid4()),
        "agent_id": str(AGENT_ID),
        "scope": "global",
        "status": "pending",
        "script_url": f"/api/agents/{AGENT_ID}/install/scripts/global.ps1",
    }


@pytest.mark.asyncio
async def test_install_requires_auth():
    """POST /api/agents/{id}/install without token → 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            f"/api/agents/{AGENT_ID}/install",
            json={"scope": "global"},
        )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_install_invalid_scope_returns_422():
    """Invalid scope value → 422."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            f"/api/agents/{AGENT_ID}/install",
            json={"scope": "invalid_scope"},
            headers=_auth_headers(),
        )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_install_returns_installation_id_and_script_url():
    """POST install with valid auth + scope → 200 with installation_id and script_url."""
    mock_result = _make_mock_install_result()

    with patch(
        "backend.src.services.installation_service.InstallationService.create_installation",
        new_callable=AsyncMock,
    ) as mock_create:
        mock_create.return_value = mock_result
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/agents/{AGENT_ID}/install",
                json={"scope": "global"},
                headers=_auth_headers(),
            )

    assert response.status_code == 200
    data = response.json()
    assert "installation_id" in data
    assert "script_url" in data
    assert "status" in data


@pytest.mark.asyncio
async def test_install_project_scope_accepted():
    """POST install with scope=project is accepted."""
    mock_result = _make_mock_install_result()
    mock_result["scope"] = "project"

    with patch(
        "backend.src.services.installation_service.InstallationService.create_installation",
        new_callable=AsyncMock,
    ) as mock_create:
        mock_create.return_value = mock_result
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/agents/{AGENT_ID}/install",
                json={"scope": "project"},
                headers=_auth_headers(),
            )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_install_agent_not_found_returns_404():
    """POST install for non-existent agent → 404."""
    with patch(
        "backend.src.services.installation_service.InstallationService.create_installation",
        new_callable=AsyncMock,
    ) as mock_create:
        mock_create.return_value = None
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/agents/{uuid.uuid4()}/install",
                json={"scope": "global"},
                headers=_auth_headers(),
            )

    assert response.status_code == 404
