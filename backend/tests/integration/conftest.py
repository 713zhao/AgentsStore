"""
Integration test configuration.

Provides a default async DB session mock so that request-body Pydantic validation
tests (expecting 422) don't fail with 500 due to an uninitialized DB connection.

Tests that need specific DB behaviour override `get_db` themselves inside the test.
"""
import pytest
from unittest.mock import AsyncMock, MagicMock
from backend.src.main import app
from backend.src.database import get_db


@pytest.fixture(autouse=True)
def override_db():
    """
    Replace the real `get_db` dependency with a minimal async generator that
    yields a MagicMock session.  This allows Pydantic request-body validation
    (422 responses) to be tested without a live PostgreSQL database.

    Individual tests that need custom DB behaviour should set
    `app.dependency_overrides[get_db]` themselves, which takes precedence.
    """
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None

    mock_session = AsyncMock()
    mock_session.execute.return_value = mock_result
    mock_session.commit = AsyncMock()
    mock_session.refresh = AsyncMock()

    async def _default_db():
        yield mock_session

    # Only set if the test hasn't already overridden it
    if get_db not in app.dependency_overrides:
        app.dependency_overrides[get_db] = _default_db

    yield

    # Restore: clear any overrides the test may have set
    app.dependency_overrides.pop(get_db, None)
