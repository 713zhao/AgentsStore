"""
Unit tests for file upload validation (T065).
Tests: 5MB individual limit, 15MB total cap, extension checking, malicious content.
"""
import pytest
import io
from unittest.mock import AsyncMock, MagicMock


def _make_upload_file(content: bytes, filename: str, content_type: str = "text/markdown"):
    """Create a minimal UploadFile-like mock."""
    mock = MagicMock()
    mock.filename = filename
    mock.content_type = content_type
    mock.read = AsyncMock(return_value=content)
    mock.seek = AsyncMock()
    return mock


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_valid_small_file_passes():
    """A small .md file under 5MB passes validation."""
    from backend.src.services.file_validator import FileValidationService
    content = b"# My Agent\n\nDescription here."
    f = _make_upload_file(content, "agent.md")
    svc = FileValidationService()
    result = await svc.validate_single_file(f)
    assert result == content


@pytest.mark.asyncio
async def test_individual_file_over_5mb_raises():
    """A file larger than 5MB raises FileValidationError."""
    from backend.src.services.file_validator import FileValidationService, FileValidationError
    content = b"x" * (5 * 1024 * 1024 + 1)  # 5MB + 1 byte
    f = _make_upload_file(content, "agent.md")
    svc = FileValidationService()
    with pytest.raises(FileValidationError, match="exceeds"):
        await svc.validate_single_file(f)


@pytest.mark.asyncio
async def test_disallowed_extension_raises():
    """A .exe file raises FileValidationError."""
    from backend.src.services.file_validator import FileValidationService, FileValidationError
    f = _make_upload_file(b"binary content", "agent.exe", "application/octet-stream")
    svc = FileValidationService()
    with pytest.raises(FileValidationError, match="extension"):
        await svc.validate_single_file(f)


@pytest.mark.asyncio
async def test_total_size_over_15mb_raises():
    """Cumulative file size above 15MB raises FileValidationError with 'total' in message."""
    from backend.src.services.file_validator import FileValidationService, FileValidationError
    # 4 files × 4 MB each = 16 MB total; each file is individually within the 5 MB limit
    chunk = b"x" * (4 * 1024 * 1024)  # 4 MB each
    files = [
        _make_upload_file(chunk, "agent.md"),
        _make_upload_file(chunk, "skills.md"),
        _make_upload_file(chunk, "tools.md"),
        _make_upload_file(chunk, "extra.md"),  # 4th file pushes total to 16 MB > 15 MB
    ]
    svc = FileValidationService()
    with pytest.raises(FileValidationError, match="total"):
        await svc.validate_files(files)


@pytest.mark.asyncio
async def test_total_size_exactly_15mb_passes():
    """Cumulative size exactly at 15MB limit passes."""
    from backend.src.services.file_validator import FileValidationService
    chunk = b"x" * (5 * 1024 * 1024)  # 3 × 5MB = exactly 15MB
    files = [
        _make_upload_file(chunk, "agent.md"),
        _make_upload_file(chunk, "skills.md"),
        _make_upload_file(chunk, "tools.md"),
    ]
    svc = FileValidationService()
    results = await svc.validate_files(files)
    assert len(results) == 3


@pytest.mark.asyncio
async def test_malicious_script_tag_raises():
    """Markdown containing <script> tag raises FileValidationError."""
    from backend.src.services.file_validator import FileValidationService, FileValidationError
    content = b"# Agent\n\n<script>alert('xss')</script>"
    f = _make_upload_file(content, "agent.md")
    svc = FileValidationService()
    with pytest.raises(FileValidationError, match="malicious|security"):
        await svc.validate_single_file(f)


@pytest.mark.asyncio
async def test_clean_markdown_with_code_blocks_passes():
    """Markdown with safe code blocks passes malicious-content check."""
    content = b"# Agent\n\n```python\nprint('hello')\n```\n"
    from backend.src.services.file_validator import FileValidationService
    f = _make_upload_file(content, "agent.md")
    svc = FileValidationService()
    result = await svc.validate_single_file(f)
    assert result == content


@pytest.mark.asyncio
async def test_empty_file_raises():
    """Empty file raises FileValidationError."""
    from backend.src.services.file_validator import FileValidationService, FileValidationError
    f = _make_upload_file(b"", "agent.md")
    svc = FileValidationService()
    with pytest.raises(FileValidationError, match="empty"):
        await svc.validate_single_file(f)
