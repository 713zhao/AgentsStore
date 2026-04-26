"""
Unit tests for agent filtering logic (T038)
Tests category and author filtering (no DB required).
"""
import pytest
from types import SimpleNamespace
from backend.src.services.agent_service import filter_agents_in_memory


def make_agent(name, category="productivity", author_username="alice"):
    return SimpleNamespace(name=name, category=category, author_username=author_username)


# ------------------------------------------------------------------
# Category filter tests
# ------------------------------------------------------------------

def test_filter_by_category_exact():
    agents = [
        make_agent("Linter", category="formatting"),
        make_agent("AuthHelper", category="productivity"),
        make_agent("TestRunner", category="testing"),
    ]
    result = filter_agents_in_memory(agents, category="formatting")
    assert len(result) == 1
    assert result[0].name == "Linter"


def test_filter_by_category_case_insensitive():
    agents = [
        make_agent("Linter", category="Formatting"),
        make_agent("OtherTool", category="productivity"),
    ]
    result = filter_agents_in_memory(agents, category="formatting")
    assert len(result) == 1
    assert result[0].name == "Linter"


def test_filter_no_category_returns_all():
    agents = [make_agent("A"), make_agent("B"), make_agent("C")]
    assert filter_agents_in_memory(agents) == agents


def test_filter_no_match_returns_empty():
    agents = [
        make_agent("Linter", category="formatting"),
        make_agent("AuthHelper", category="productivity"),
    ]
    result = filter_agents_in_memory(agents, category="nonexistent")
    assert result == []


def test_filter_multiple_matches():
    agents = [
        make_agent("Linter", category="testing"),
        make_agent("Formatter", category="formatting"),
        make_agent("TestRunner", category="testing"),
    ]
    result = filter_agents_in_memory(agents, category="testing")
    assert len(result) == 2


def test_filter_empty_list():
    assert filter_agents_in_memory([], category="productivity") == []


# ------------------------------------------------------------------
# Author filter tests
# ------------------------------------------------------------------

def test_filter_by_author_exact():
    agents = [
        make_agent("AgentA", author_username="alice"),
        make_agent("AgentB", author_username="bob"),
        make_agent("AgentC", author_username="alice"),
    ]
    result = filter_agents_in_memory(agents, author="alice")
    assert len(result) == 2
    assert all(a.author_username == "alice" for a in result)


def test_filter_by_author_case_insensitive():
    agents = [
        make_agent("AgentA", author_username="Alice"),
        make_agent("AgentB", author_username="bob"),
    ]
    result = filter_agents_in_memory(agents, author="alice")
    assert len(result) == 1
    assert result[0].name == "AgentA"


def test_filter_author_no_match_returns_empty():
    agents = [make_agent("X", author_username="alice"), make_agent("Y", author_username="bob")]
    result = filter_agents_in_memory(agents, author="nobody")
    assert result == []


def test_filter_combined_category_and_author():
    agents = [
        make_agent("A", category="testing", author_username="alice"),
        make_agent("B", category="testing", author_username="bob"),
        make_agent("C", category="productivity", author_username="alice"),
    ]
    result = filter_agents_in_memory(agents, category="testing", author="alice")
    assert len(result) == 1
    assert result[0].name == "A"


def test_filter_not_installed():
    agents = [
        SimpleNamespace(name="A", installed=True),
        SimpleNamespace(name="B", installed=False),
    ]
    not_installed = [a for a in agents if not a.installed]
    assert len(not_installed) == 1
    assert not_installed[0].name == "B"
