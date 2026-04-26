"""
Integration tests for logout endpoint (T027)
Tests: POST /api/auth/logout
"""
import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, patch
from backend.src.main import app


@pytest.mark.asyncio
async def test_logout_accepts_valid_token():
    """Logout with a valid token should return 204."""
    with patch("backend.src.services.session_service.SessionService.revoke_session", new_callable=AsyncMock) as mock_revoke:
        mock_revoke.return_value = True
        from backend.src.database import get_db

        mock_session = AsyncMock()

        async def _override_db():
            yield mock_session

        app.dependency_overrides[get_db] = _override_db

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/auth/logout",
                json={"token": "some.fake.token"},
            )

        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 204


@pytest.mark.asyncio
async def test_logout_accepts_unknown_token_gracefully():
    """Logout with an unknown/already-revoked token returns 204 (idempotent)."""
    with patch("backend.src.services.session_service.SessionService.revoke_session", new_callable=AsyncMock) as mock_revoke:
        mock_revoke.return_value = False  # Token not found
        from backend.src.database import get_db

        mock_session = AsyncMock()

        async def _override_db():
            yield mock_session

        app.dependency_overrides[get_db] = _override_db

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/auth/logout",
                json={"token": "already.revoked.token"},
            )

        app.dependency_overrides.pop(get_db, None)

    # Should still return 204 — logout is idempotent
    assert response.status_code == 204


@pytest.mark.asyncio
async def test_logout_requires_token_field():
    """Logout request without token field should return 422."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/auth/logout", json={})
    assert response.status_code == 422
