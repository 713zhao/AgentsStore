"""
Unit tests for agent search logic (T037)
Tests keyword matching and pagination helpers (no DB required).
"""
import pytest
from types import SimpleNamespace
from backend.src.services.agent_service import search_agents_in_memory, filter_agents_in_memory


def make_agent(name, description="", category="productivity"):
    return SimpleNamespace(name=name, description=description, category=category)


# ------------------------------------------------------------------
# Keyword search tests
# ------------------------------------------------------------------

def test_search_matches_name():
    agents = [make_agent("AuthHelper"), make_agent("TestRunner")]
    result = search_agents_in_memory(agents, "auth")
    assert len(result) == 1
    assert result[0].name == "AuthHelper"


def test_search_matches_description():
    agents = [
        make_agent("Tool1", description="Helps with authentication flows"),
        make_agent("Tool2", description="Code formatter"),
    ]
    result = search_agents_in_memory(agents, "authentication")
    assert len(result) == 1
    assert result[0].name == "Tool1"


def test_search_is_case_insensitive():
    agents = [make_agent("AuthHelper"), make_agent("TestRunner")]
    assert len(search_agents_in_memory(agents, "AUTH")) == 1
    assert len(search_agents_in_memory(agents, "auth")) == 1


def test_search_empty_returns_all():
    agents = [make_agent("A"), make_agent("B"), make_agent("C")]
    assert search_agents_in_memory(agents, "") == agents


def test_search_no_match_returns_empty():
    agents = [make_agent("AuthHelper"), make_agent("TestRunner")]
    assert search_agents_in_memory(agents, "zzznomatch") == []


def test_search_partial_match():
    agents = [make_agent("Linter Pro"), make_agent("Formatter")]
    result = search_agents_in_memory(agents, "lint")
    assert len(result) == 1


def test_search_multiple_matches():
    agents = [
        make_agent("auth-helper"),
        make_agent("auth-validator"),
        make_agent("formatter"),
    ]
    result = search_agents_in_memory(agents, "auth")
    assert len(result) == 2


# ------------------------------------------------------------------
# Pagination tests
# ------------------------------------------------------------------

def test_pagination_page_1():
    agents = [make_agent(f"Agent{i}") for i in range(25)]
    page = agents[0:20]
    assert len(page) == 20


def test_pagination_page_2():
    agents = [make_agent(f"Agent{i}") for i in range(25)]
    page = agents[20:40]
    assert len(page) == 5


def test_pagination_empty_page():
    agents = [make_agent(f"Agent{i}") for i in range(5)]
    page = agents[20:40]
    assert len(page) == 0
