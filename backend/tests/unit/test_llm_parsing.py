"""
Unit tests for LLM response parsing (T064).
Tests extraction of description and manual from OpenAI API response JSON.
"""
import pytest
import json
from unittest.mock import AsyncMock, MagicMock, patch


# ---------------------------------------------------------------------------
# Helpers that replicate the parsing logic we'll implement in llm_service.py
# ---------------------------------------------------------------------------

def _parse_llm_result(response_text: str) -> dict:
    """Parse LLM text response into {description, manual}."""
    from backend.src.services.llm_service import parse_llm_result
    return parse_llm_result(response_text)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_parse_valid_json_response():
    """LLM returns clean JSON → both fields extracted."""
    payload = json.dumps({
        "description": "Authenticates API requests using JWT tokens.",
        "manual": "## Usage\nAdd `@auth` directive to any route.",
    })
    result = _parse_llm_result(payload)
    assert result["description"] == "Authenticates API requests using JWT tokens."
    assert "## Usage" in result["manual"]


def test_parse_json_embedded_in_markdown():
    """LLM wraps JSON in a markdown code fence → still parsed correctly."""
    payload = '```json\n{"description": "Linting agent.", "manual": "Run on save."}\n```'
    result = _parse_llm_result(payload)
    assert result["description"] == "Linting agent."
    assert result["manual"] == "Run on save."


def test_parse_missing_description_uses_fallback():
    """JSON without description field → fallback empty string."""
    payload = json.dumps({"manual": "Some manual text."})
    result = _parse_llm_result(payload)
    assert result["description"] == ""
    assert result["manual"] == "Some manual text."


def test_parse_missing_manual_uses_fallback():
    """JSON without manual field → fallback empty string."""
    payload = json.dumps({"description": "Brief desc."})
    result = _parse_llm_result(payload)
    assert result["description"] == "Brief desc."
    assert result["manual"] == ""


def test_parse_invalid_json_returns_fallback():
    """Non-JSON text → both fields fall back to empty strings."""
    result = _parse_llm_result("This is just plain text, not JSON.")
    assert result["description"] == ""
    assert result["manual"] == ""


def test_parse_empty_string_returns_fallback():
    """Empty response → both fields fall back to empty strings."""
    result = _parse_llm_result("")
    assert result["description"] == ""
    assert result["manual"] == ""


def test_parse_truncates_long_description():
    """Description longer than 500 chars is truncated."""
    long_desc = "x" * 600
    payload = json.dumps({"description": long_desc, "manual": "ok"})
    result = _parse_llm_result(payload)
    assert len(result["description"]) <= 500


@pytest.mark.asyncio
async def test_analyze_agent_files_returns_parsed_dict():
    """LLMService.analyze_agent_files() calls OpenAI and returns parsed result."""
    from backend.src.services.llm_service import LLMService
    mock_response = MagicMock()
    mock_response.choices = [
        MagicMock(message=MagicMock(content=json.dumps({
            "description": "Auth agent.",
            "manual": "## Setup\nInstall and configure.",
        })))
    ]
    with patch(
        "backend.src.services.llm_service.AsyncOpenAI",
        return_value=MagicMock(
            chat=MagicMock(
                completions=MagicMock(
                    create=AsyncMock(return_value=mock_response)
                )
            )
        ),
    ):
        service = LLMService()
        result = await service.analyze_agent_files(
            agent_file_content="# Auth Agent\nHandles JWT auth.",
            skills_file_content=None,
        )
    assert result["description"] == "Auth agent."
    assert "## Setup" in result["manual"]


@pytest.mark.asyncio
async def test_analyze_agent_files_uses_fallback_model_on_error():
    """When primary GPT-4 call fails, service retries with GPT-3.5."""
    import openai
    from backend.src.services.llm_service import LLMService

    call_count = 0
    fallback_response = MagicMock()
    fallback_response.choices = [
        MagicMock(message=MagicMock(content=json.dumps({
            "description": "Fallback desc.",
            "manual": "Fallback manual.",
        })))
    ]

    async def _side_effect(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise openai.RateLimitError("quota exceeded", response=MagicMock(status_code=429), body={})
        return fallback_response

    with patch(
        "backend.src.services.llm_service.AsyncOpenAI",
        return_value=MagicMock(
            chat=MagicMock(
                completions=MagicMock(create=AsyncMock(side_effect=_side_effect))
            )
        ),
    ):
        service = LLMService()
        result = await service.analyze_agent_files("# My Agent", None)

    assert call_count == 2
    assert result["description"] == "Fallback desc."
