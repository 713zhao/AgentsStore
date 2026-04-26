"""
Unit tests for installation script generation (T051).
Tests correct path construction for Windows/Linux/macOS, global vs project scope.
No DB required — tests pure functions from InstallationService helpers.
"""
import pytest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

# We import only after all backend packages are importable
from backend.src.services.installation_service import (
    build_global_ps1_script,
    build_project_ps1_script,
    build_global_sh_script,
    build_project_sh_script,
)

AGENT_ID = uuid.UUID("11111111-2222-3333-4444-555555555555")
AGENT_SLUG = "my-auth-agent"
VERSION = "1.0.0"
AGENT_FILE = "agents/my-auth-agent/1.0.0/agent.md"
SKILLS_FILE = "agents/my-auth-agent/1.0.0/skills.md"


# ---------------------------------------------------------------------------
# PowerShell (Windows) scripts
# ---------------------------------------------------------------------------

def test_global_ps1_contains_agent_id():
    script = build_global_ps1_script(AGENT_ID, AGENT_SLUG, VERSION, AGENT_FILE, SKILLS_FILE)
    assert str(AGENT_ID) in script


def test_global_ps1_targets_user_data_path():
    script = build_global_ps1_script(AGENT_ID, AGENT_SLUG, VERSION, AGENT_FILE, SKILLS_FILE)
    # Global install should reference the VS Code user data / extensions directory
    assert "AppData" in script or "vscode" in script.lower()


def test_project_ps1_targets_workspace_path():
    script = build_project_ps1_script(AGENT_ID, AGENT_SLUG, VERSION, AGENT_FILE, SKILLS_FILE)
    assert ".github" in script or ".vscode" in script


def test_global_ps1_downloads_agent_file():
    script = build_global_ps1_script(AGENT_ID, AGENT_SLUG, VERSION, AGENT_FILE, SKILLS_FILE)
    assert AGENT_FILE in script or AGENT_SLUG in script


def test_project_ps1_downloads_agent_file():
    script = build_project_ps1_script(AGENT_ID, AGENT_SLUG, VERSION, AGENT_FILE, SKILLS_FILE)
    assert AGENT_FILE in script or AGENT_SLUG in script


# ---------------------------------------------------------------------------
# Bash (Linux / macOS) scripts
# ---------------------------------------------------------------------------

def test_global_sh_contains_agent_id():
    script = build_global_sh_script(AGENT_ID, AGENT_SLUG, VERSION, AGENT_FILE, SKILLS_FILE)
    assert str(AGENT_ID) in script


def test_global_sh_targets_home_directory():
    script = build_global_sh_script(AGENT_ID, AGENT_SLUG, VERSION, AGENT_FILE, SKILLS_FILE)
    assert "$HOME" in script or "~/" in script or ".vscode" in script


def test_project_sh_targets_workspace():
    script = build_project_sh_script(AGENT_ID, AGENT_SLUG, VERSION, AGENT_FILE, SKILLS_FILE)
    assert ".github" in script or ".vscode" in script


def test_global_sh_uses_bash_shebang():
    script = build_global_sh_script(AGENT_ID, AGENT_SLUG, VERSION, AGENT_FILE, SKILLS_FILE)
    assert script.startswith("#!/")


def test_project_sh_uses_bash_shebang():
    script = build_project_sh_script(AGENT_ID, AGENT_SLUG, VERSION, AGENT_FILE, SKILLS_FILE)
    assert script.startswith("#!/")
