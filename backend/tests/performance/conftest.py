"""
Performance test configuration — provides a default async DB session mock.
"""
import pytest
from unittest.mock import AsyncMock, MagicMock
from backend.src.main import app
from backend.src.database import get_db


@pytest.fixture(autouse=True)
def override_db():
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None

    mock_session = AsyncMock()
    mock_session.execute.return_value = mock_result
    mock_session.commit = AsyncMock()
    mock_session.refresh = AsyncMock()

    async def _default_db():
        yield mock_session

    if get_db not in app.dependency_overrides:
        app.dependency_overrides[get_db] = _default_db

    yield

    app.dependency_overrides.pop(get_db, None)
