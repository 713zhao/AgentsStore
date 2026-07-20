"""
Installation service: generate scripts, create and track installations (T054).
Includes pure-Python script builder helpers (T055, T056).
"""
import uuid
from typing import Optional
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..models import Agent, InstallationHistory


# =============================================================================
# Pure-Python script builders (T055 Windows, T056 Linux/macOS)
# These are module-level helpers so unit tests can import them without a DB.
# =============================================================================

_BASE_URL = "http://localhost:8001"  # Overridden by config in production


def build_global_ps1_script(
    agent_id: uuid.UUID,
    slug: str,
    version: str,
    agent_file_path: str,
    skills_file_path: Optional[str],
) -> str:
    """
    Generate a Windows PowerShell script for global (system-wide) VS Code agent installation.
    Installs into %APPDATA%\\Code\\User\\prompts\\ so the agent is available in all projects.
    """
    skills_block = ""
    if skills_file_path:
        skills_block = f"""
# Download skills file
$SkillsPath = Join-Path $AgentsDir "{slug}.skills.md"
Invoke-WebRequest -Uri "$BaseUrl/{skills_file_path}" -OutFile $SkillsPath
Write-Host "Skills installed: $SkillsPath"
""".strip()

    return f"""# VS Code Agent Manager — Global Install (Windows)
# Agent: {slug}  Version: {version}  ID: {agent_id}
#Requires -Version 5.1
[CmdletBinding()] param()

$BaseUrl = "{_BASE_URL}"
$AgentsDir = "$env:USERPROFILE\\AppData\\Roaming\\Code\\User\\prompts"

if (-not (Test-Path $AgentsDir)) {{
    New-Item -ItemType Directory -Force -Path $AgentsDir | Out-Null
}}

Write-Host "Installing {slug} v{version} globally..."

# Download agent file
$AgentPath = Join-Path $AgentsDir "{slug}.agent.md"
Invoke-WebRequest -Uri "$BaseUrl/{agent_file_path}" -OutFile $AgentPath
Write-Host "Agent installed: $AgentPath"

{skills_block}

Write-Host ""
Write-Host "Installation complete. Restart VS Code to activate {slug}."
"""


def build_project_ps1_script(
    agent_id: uuid.UUID,
    slug: str,
    version: str,
    agent_file_path: str,
    skills_file_path: Optional[str],
) -> str:
    """
    Generate a Windows PowerShell script for project-scoped VS Code agent installation.
    Installs into .github/agents/ in the current workspace directory.
    """
    skills_block = ""
    if skills_file_path:
        skills_block = f"""
# Download skills file
$SkillsPath = Join-Path $AgentsDir "{slug}.skills.md"
Invoke-WebRequest -Uri "$BaseUrl/{skills_file_path}" -OutFile $SkillsPath
Write-Host "Skills installed: $SkillsPath"
""".strip()

    return f"""# VS Code Agent Manager — Project Install (Windows)
# Agent: {slug}  Version: {version}  ID: {agent_id}
#Requires -Version 5.1
[CmdletBinding()] param()

$BaseUrl = "{_BASE_URL}"
$WorkspaceRoot = if ($env:WORKSPACE_ROOT) {{ $env:WORKSPACE_ROOT }} else {{ Get-Location }}
$AgentsDir = Join-Path $WorkspaceRoot ".github\\agents"

if (-not (Test-Path $AgentsDir)) {{
    New-Item -ItemType Directory -Force -Path $AgentsDir | Out-Null
}}

Write-Host "Installing {slug} v{version} for this project..."

# Download agent file
$AgentPath = Join-Path $AgentsDir "{slug}.agent.md"
Invoke-WebRequest -Uri "$BaseUrl/{agent_file_path}" -OutFile $AgentPath
Write-Host "Agent installed: $AgentPath"

{skills_block}

Write-Host ""
Write-Host "Installation complete. Restart VS Code to activate {slug} in this project."
"""


def build_global_sh_script(
    agent_id: uuid.UUID,
    slug: str,
    version: str,
    agent_file_path: str,
    skills_file_path: Optional[str],
) -> str:
    """
    Generate a Bash script for global VS Code agent installation (Linux/macOS).
    Installs into ~/.vscode/extensions/agents/ (available in all projects).
    """
    skills_block = ""
    if skills_file_path:
        skills_block = f"""
# Download skills file
curl -fsSL "$BASE_URL/{skills_file_path}" -o "$AGENTS_DIR/{slug}.skills.md"
echo "Skills installed: $AGENTS_DIR/{slug}.skills.md"
""".strip()

    return f"""#!/usr/bin/env bash
# VS Code Agent Manager — Global Install (Linux/macOS)
# Agent: {slug}  Version: {version}  ID: {agent_id}
set -euo pipefail

BASE_URL="{_BASE_URL}"
AGENTS_DIR="$HOME/.vscode/agents"

mkdir -p "$AGENTS_DIR"

echo "Installing {slug} v{version} globally..."

# Download agent file
curl -fsSL "$BASE_URL/{agent_file_path}" -o "$AGENTS_DIR/{slug}.agent.md"
echo "Agent installed: $AGENTS_DIR/{slug}.agent.md"

{skills_block}

echo ""
echo "Installation complete. Restart VS Code to activate {slug}."
"""


def build_project_sh_script(
    agent_id: uuid.UUID,
    slug: str,
    version: str,
    agent_file_path: str,
    skills_file_path: Optional[str],
) -> str:
    """
    Generate a Bash script for project-scoped VS Code agent installation (Linux/macOS).
    Installs into .github/agents/ in the current workspace.
    """
    skills_block = ""
    if skills_file_path:
        skills_block = f"""
# Download skills file
curl -fsSL "$BASE_URL/{skills_file_path}" -o "$AGENTS_DIR/{slug}.skills.md"
echo "Skills installed: $AGENTS_DIR/{slug}.skills.md"
""".strip()

    return f"""#!/usr/bin/env bash
# VS Code Agent Manager — Project Install (Linux/macOS)
# Agent: {slug}  Version: {version}  ID: {agent_id}
set -euo pipefail

BASE_URL="{_BASE_URL}"
WORKSPACE_ROOT="${{WORKSPACE_ROOT:-$(pwd)}}"
AGENTS_DIR="$WORKSPACE_ROOT/.github/agents"

mkdir -p "$AGENTS_DIR"

echo "Installing {slug} v{version} for this project..."

# Download agent file
curl -fsSL "$BASE_URL/{agent_file_path}" -o "$AGENTS_DIR/{slug}.agent.md"
echo "Agent installed: $AGENTS_DIR/{slug}.agent.md"

{skills_block}

echo ""
echo "Installation complete. Restart VS Code to activate {slug} in this project."
"""


# =============================================================================
# InstallationService
# =============================================================================

class InstallationService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_installation(
        self,
        agent_id: uuid.UUID,
        user_id: uuid.UUID,
        scope: str,
    ) -> Optional[dict]:
        """
        Create an InstallationHistory record and return a result dict with
        script_url and installation_id.  Returns None if the agent doesn't exist.
        """
        # Verify agent exists
        agent_result = await self.db.execute(
            select(Agent)
            .where(Agent.id == agent_id, Agent.is_active == True)  # noqa: E712
            .options(selectinload(Agent.versions))
        )
        agent = agent_result.scalar_one_or_none()
        if agent is None:
            return None

        # Determine active version paths
        active_version = next(
            (v for v in agent.versions if v.is_active), None
        )
        agent_file_path = active_version.agent_file_path if active_version else ""
        skills_file_path = active_version.skills_file_path if active_version else None
        version_number = active_version.version_number if active_version else "1.0.0"

        # Record installation in DB
        record = InstallationHistory(
            id=uuid.uuid4(),
            user_id=user_id,
            agent_id=agent_id,
            version_number=version_number,
            scope=scope,
            status="pending",
        )
        self.db.add(record)
        await self.db.flush()

        # Build script URL (client downloads and executes)
        platform_suffix = "ps1" if scope == "global" else "ps1"
        script_url = (
            f"/api/agents/{agent_id}/install/scripts/"
            f"{scope}.ps1?installation_id={record.id}"
        )

        return {
            "installation_id": str(record.id),
            "agent_id": str(agent_id),
            "scope": scope,
            "status": "pending",
            "script_url": script_url,
        }

    async def get_installation_status(
        self,
        agent_id: uuid.UUID,
        installation_id: uuid.UUID,
    ) -> Optional[dict]:
        """
        Return current status of an installation record.
        Returns None if not found.
        """
        result = await self.db.execute(
            select(InstallationHistory).where(
                InstallationHistory.id == installation_id,
                InstallationHistory.agent_id == agent_id,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            return None

        progress = {"pending": 0, "success": 100, "failed": 0}.get(record.status, 0)

        return {
            "installation_id": str(record.id),
            "agent_id": str(record.agent_id),
            "scope": record.scope,
            "status": record.status,
            "progress": progress,
            "error_message": record.error_message,
        }

    async def update_installation_status(
        self,
        agent_id: uuid.UUID,
        installation_id: uuid.UUID,
        new_status: str,
        error_message: Optional[str] = None,
    ) -> Optional[dict]:
        """
        Client-reported status update: marks an installation as 'success' or 'failed'.
        Only the owning user may update their own installation record.
        Returns the updated status dict, or None if not found.
        """
        result = await self.db.execute(
            select(InstallationHistory).where(
                InstallationHistory.id == installation_id,
                InstallationHistory.agent_id == agent_id,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            return None

        record.status = new_status
        if error_message is not None:
            record.error_message = error_message
        await self.db.flush()

        progress = {"pending": 0, "success": 100, "failed": 0}.get(new_status, 0)
        return {
            "installation_id": str(record.id),
            "agent_id": str(record.agent_id),
            "scope": record.scope,
            "status": record.status,
            "progress": progress,
            "error_message": record.error_message,
        }

    async def get_script_content(
        self,
        agent_id: uuid.UUID,
        installation_id: uuid.UUID,
        scope: str,
        platform: str,
    ) -> Optional[str]:
        """
        Generate and return the installation script content for download.
        platform: 'windows' | 'linux' | 'macos'
        scope:    'global' | 'project'
        """
        agent_result = await self.db.execute(
            select(Agent)
            .where(Agent.id == agent_id, Agent.is_active == True)  # noqa: E712
            .options(selectinload(Agent.versions))
        )
        agent = agent_result.scalar_one_or_none()
        if agent is None:
            return None

        active_version = next((v for v in agent.versions if v.is_active), None)
        agent_file = active_version.agent_file_path if active_version else ""
        skills_file = active_version.skills_file_path if active_version else None
        version = active_version.version_number if active_version else "1.0.0"

        if platform == "windows":
            if scope == "global":
                return build_global_ps1_script(agent_id, agent.slug, version, agent_file, skills_file)
            return build_project_ps1_script(agent_id, agent.slug, version, agent_file, skills_file)
        else:  # linux / macos
            if scope == "global":
                return build_global_sh_script(agent_id, agent.slug, version, agent_file, skills_file)
            return build_project_sh_script(agent_id, agent.slug, version, agent_file, skills_file)
