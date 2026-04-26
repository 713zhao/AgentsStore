"""
Integration tests for GET /api/agents/{agent_id}/install/{installation_id} (T053).
Verifies: status polling returns correct fields, auth required, 404 for unknown id.
"""
import pytest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport
from backend.src.main import app
from backend.src.security.jwt_handler import create_access_token


AGENT_ID = uuid.uuid4()
INSTALL_ID = uuid.uuid4()
USER_ID = uuid.uuid4()


def _auth_headers():
    token, _ = create_access_token(USER_ID)
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_status_requires_auth():
    """GET installation status without token → 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            f"/api/agents/{AGENT_ID}/install/{INSTALL_ID}"
        )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_status_returns_correct_fields():
    """GET status returns installation_id, status, progress, agent_id."""
    mock_status = {
        "installation_id": str(INSTALL_ID),
        "agent_id": str(AGENT_ID),
        "status": "pending",
        "progress": 0,
        "error_message": None,
        "scope": "global",
    }

    with patch(
        "backend.src.services.installation_service.InstallationService.get_installation_status",
        new_callable=AsyncMock,
    ) as mock_get:
        mock_get.return_value = mock_status
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(
                f"/api/agents/{AGENT_ID}/install/{INSTALL_ID}",
                headers=_auth_headers(),
            )

    assert response.status_code == 200
    data = response.json()
    assert data["installation_id"] == str(INSTALL_ID)
    assert data["status"] in ("pending", "success", "failed")
    assert "progress" in data


@pytest.mark.asyncio
async def test_status_success_state():
    """GET status for completed installation returns status=success."""
    mock_status = {
        "installation_id": str(INSTALL_ID),
        "agent_id": str(AGENT_ID),
        "status": "success",
        "progress": 100,
        "error_message": None,
        "scope": "global",
    }

    with patch(
        "backend.src.services.installation_service.InstallationService.get_installation_status",
        new_callable=AsyncMock,
    ) as mock_get:
        mock_get.return_value = mock_status
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(
                f"/api/agents/{AGENT_ID}/install/{INSTALL_ID}",
                headers=_auth_headers(),
            )

    assert response.status_code == 200
    assert response.json()["status"] == "success"


@pytest.mark.asyncio
async def test_status_not_found_returns_404():
    """GET status for unknown installation_id → 404."""
    with patch(
        "backend.src.services.installation_service.InstallationService.get_installation_status",
        new_callable=AsyncMock,
    ) as mock_get:
        mock_get.return_value = None
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(
                f"/api/agents/{AGENT_ID}/install/{uuid.uuid4()}",
                headers=_auth_headers(),
            )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_status_invalid_uuid_returns_422():
    """GET status with non-UUID installation_id → 422."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            f"/api/agents/{AGENT_ID}/install/not-a-uuid",
            headers=_auth_headers(),
        )
    assert response.status_code == 422
