"""
Agent API endpoints (T042, T043) — Discovery phase
GET /api/agents            - paginated list with search/filter
GET /api/agents/{agent_id} - full agent + versions
POST /api/agents           - create agent with file upload (T070)
PUT  /api/agents/{agent_id} - update agent / upload new version (T072)
DELETE /api/agents/{agent_id} - soft-delete agent (T073)
"""
import uuid
import re
from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File, Form, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional
import json as _json
from datetime import datetime
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
import io
import zipfile

from ...database import get_db
from ...models import Agent, AgentComment, AgentVersion, User
from ...services.agent_service import AgentService
from ...services.file_processor import FileProcessorService
from ...services.file_validator import FileValidationError, FileValidationService
from ...services.versioning_service import VersioningService
from ...services.llm_service import LLMService
from ...schemas import AgentListResponse, AgentDetailResponse, AgentCreateResponse, AgentResponse, AgentUpdateRequest, AgentVersionResponse, CommentCreate, CommentResponse
from ...security.jwt_handler import decode_access_token

router = APIRouter()


def _extract_version_from_text(text: str) -> Optional[str]:
    """Extract version from file/manual text; normalize to vMM.mm.pp format."""
    if not text:
        return None
    patterns = [
        r"(?im)^\s*(?:version|ver)\s*[:=]\s*v?(\d{1,3})(?:\.(\d{1,3}))?(?:\.(\d{1,3}))?\b",
        r"(?i)\bv(\d{1,3})\.(\d{1,3})\.(\d{1,3})\b",
        r"(?i)\b(\d{1,3})\.(\d{1,3})\.(\d{1,3})\b",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if not m:
            continue
        major = int(m.group(1) or 1)
        minor = int(m.group(2) or 1)
        patch = int(m.group(3) or 1)
        return f"v{major:02d}.{minor:02d}.{patch:02d}"
    return None


def _optional_user_id(request: Request) -> Optional[uuid.UUID]:
    """
    Extract user_id from the JWT bearer token if present and valid.
    Returns None for unauthenticated requests — does NOT raise.
    """
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    try:
        payload = decode_access_token(auth.split(" ", 1)[1])
        sub = payload.get("sub")
        return uuid.UUID(sub) if sub else None
    except Exception:
        return None


def _require_user_id(request: Request) -> uuid.UUID:
    """Extract user_id from Authorization header; raise 401 if missing/invalid."""
    user_id = _optional_user_id(request)
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user_id


@router.get("", response_model=AgentListResponse)
async def list_agents(
    request: Request,
    search: Optional[str] = Query(None, max_length=200),
    category: Optional[str] = Query(None, max_length=100),
    author: Optional[str] = Query(None, max_length=100, description="Filter by author username"),
    installed: Optional[bool] = Query(None, description="Filter to agents installed by the current user"),
    sort: str = Query("newest", pattern="^(newest|popular|name)$"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """
    Return paginated list of active agents.

    Query params:
    - **search**: keyword filter on name/description
    - **category**: exact category match
    - **author**: filter by author username
    - **installed**: `true` to return only agents installed by the authenticated user
    - **sort**: `newest` | `popular` | `name`
    - **page**: 1-based page number
    - **limit**: results per page (max 100)
    """
    # Fallback to mock data in development mode
    from ...services.mock_data_service import MockAgentData
    from ...config import settings
    
    if settings.storage_backend == "json":
        agents = MockAgentData.get_sample_agents(search=search, category=category)
        limit = min(limit, 100)
        offset = (page - 1) * limit
        total = len(agents)
        paginated = agents[offset:offset + limit]
        return AgentListResponse(agents=paginated, total=total, page=page, limit=limit)
    
    # Original database-based implementation
    try:
        installed_by_user_id: Optional[uuid.UUID] = None
        if installed is True:
            installed_by_user_id = _optional_user_id(request)

        svc = AgentService(db)
        result = await svc.list_agents(
            search=search,
            category=category,
            author=author,
            installed_by_user_id=installed_by_user_id,
            sort=sort,
            page=page,
            limit=limit,
        )
        return result
    except Exception as e:
        # In production, re-raise the exception
        raise


@router.get("/duplicate-check")
async def check_agent_name_duplicate(
    request: Request,
    name: str = Query(..., min_length=1, max_length=255),
    db: AsyncSession = Depends(get_db),
):
    """Check whether an agent name already exists and whether it belongs to the current user."""
    user_id = _require_user_id(request)
    normalized = name.strip().lower()

    result = await db.execute(
        select(Agent.id, Agent.author_id, User.username, User.email)
        .join(User, User.id == Agent.author_id)
        .where(Agent.is_active == True, func.lower(Agent.name) == normalized)  # noqa: E712
    )

    same_user_exists = False
    other_users = []
    seen_other = set()

    for _agent_id, author_id, username, email in result.all():
        if author_id == user_id:
            same_user_exists = True
            continue
        key = str(author_id)
        if key in seen_other:
            continue
        seen_other.add(key)
        other_users.append({
            "author_id": str(author_id),
            "username": username,
            "email": email,
        })

    return {
        "exists": bool(same_user_exists or other_users),
        "same_user_exists": same_user_exists,
        "other_users": other_users,
    }


@router.get("/me", response_model=AgentListResponse)
async def list_my_agents(
    request: Request,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """Return agents published by the currently authenticated user."""
    from ...config import settings
    user_id = _require_user_id(request)
    limit = min(limit, 100)
    offset = (page - 1) * limit

    if settings.storage_backend == "json":
        from ...services.mock_data_service import MockAgentData
        agents = MockAgentData.get_agents_by_author(str(user_id))
        total = len(agents)
        paginated = agents[offset:offset + limit]
        return AgentListResponse(agents=paginated, total=total, page=page, limit=limit)

    svc = AgentService(db)
    result = await svc.list_my_agents(author_id=user_id, page=page, limit=limit)
    return result


@router.get("/collection/my-agents", response_model=AgentListResponse)
async def get_user_collection(
    request: Request,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """
    Return agents that the currently authenticated user has added to their collection.
    This includes agents from other authors that they've explicitly added.
    """
    from ...config import settings
    user_id = _require_user_id(request)
    limit = min(limit, 100)
    offset = (page - 1) * limit

    if settings.storage_backend == "json":
        from ...services.mock_data_service import MockAgentData
        agents = MockAgentData.get_user_collection(str(user_id))
        total = len(agents)
        paginated = agents[offset:offset + limit]
        return AgentListResponse(agents=paginated, total=total, page=page, limit=limit)

    # Get all UserAgentInteraction records for this user
    from ...models import UserAgentInteraction
    
    count_result = await db.execute(
        select(UserAgentInteraction).where(UserAgentInteraction.user_id == user_id)
    )
    all_interactions = count_result.scalars().all()
    total = len(all_interactions)
    
    # Get the agent IDs from interactions
    agent_ids = [inter.agent_id for inter in all_interactions]
    
    if not agent_ids:
        return AgentListResponse(agents=[], total=0, page=page, limit=limit)
    
    # Fetch agent details for these IDs
    result = await db.execute(
        select(Agent)
        .where(Agent.id.in_(agent_ids), Agent.is_active == True)  # noqa: E712
        .offset(offset)
        .limit(limit)
    )
    agents = result.scalars().all()

    # Pre-load authors while in async context (avoids lazy-loading errors)
    if agents:
        from ...models import User
        authors_result = await db.execute(
            select(User).where(User.id.in_([a.author_id for a in agents]))
        )
        authors_by_id = {u.id: u for u in authors_result.scalars().all()}
        for a in agents:
            object.__setattr__(a, 'author', authors_by_id.get(a.author_id))

    return AgentListResponse(agents=list(agents), total=total, page=page, limit=limit)


@router.get("/{agent_id}", response_model=AgentDetailResponse)
async def get_agent(
    agent_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """
    Return full agent detail including version history and author info.
    """
    from ...config import settings
    if settings.storage_backend == "json":
        from ...services.mock_data_service import MockAgentData
        agent = MockAgentData.get_agent_by_id(str(agent_id))
        if not agent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
        return agent

    svc = AgentService(db)
    agent = await svc.get_agent_by_id(agent_id)
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found",
        )
    return agent


@router.get("/{agent_id}/download")
async def download_agent(
    agent_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """
    Download agent as a VBS (VBScript) file that one-click installs to .copilot folders.
    The script creates .copilot\agents directory and installs the agent.md file there.
    Users simply double-click the downloaded .vbs file to install - no PowerShell needed!
    """
    from ...config import settings
    
    # Get agent
    if settings.storage_backend == "json":
        from ...services.mock_data_service import MockAgentData
        agent = MockAgentData.get_agent_by_id(str(agent_id))
        if not agent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    else:
        svc = AgentService(db)
        agent = await svc.get_agent_by_id(agent_id)
        if not agent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    agent_name = agent.get("name") if isinstance(agent, dict) else agent.name
    agent_slug = agent.get("slug") if isinstance(agent, dict) else agent.slug
    agent_content = agent.get("manual") if isinstance(agent, dict) else (agent.manual or "# Agent Manual")
    
    # Build VBS write statements for each line of agent content
    # Need to escape double quotes for VBS string literals
    agent_lines = agent_content.split('\n')
    vbs_write_lines = []
    for line in agent_lines:
        escaped_line = line.replace('"', '""')  # Escape quotes for VBS
        vbs_write_lines.append(f'    objFile.WriteLine("{escaped_line}")')
    vbs_write_content = '\n'.join(vbs_write_lines)
    
    # Generate VBS installation script - one double-click installation!
    vbs_script = f"""' Auto-install script for: {agent_name}
' Simply double-click this file to install the agent
' No PowerShell knowledge required!

On Error Resume Next
Set objShell = CreateObject("WScript.Shell")
Set objFSO = CreateObject("Scripting.FileSystemObject")

strUserProfile = objShell.ExpandEnvironmentStrings("%USERPROFILE%")
strAgentDir = strUserProfile & "\\.copilot\\agents"
strToolsDir = strUserProfile & "\\.copilot\\tools"
strAgentFile = strAgentDir & "\\{agent_slug}.agent.md"

' Create directories
If Not objFSO.FolderExists(strAgentDir) Then
    objFSO.CreateFolder(strAgentDir)
End If

If Not objFSO.FolderExists(strToolsDir) Then
    objFSO.CreateFolder(strToolsDir)
End If

' Write agent content
Set objFile = objFSO.CreateTextFile(strAgentFile, True)
{vbs_write_content}
objFile.Close()

' Success message
MsgBox "✓ Installation Complete!" & vbCrLf & vbCrLf & _
        "Agent installed to:" & vbCrLf & _
        strAgentFile & vbCrLf & vbCrLf & _
        "Next step: Restart VS Code to load the new agent", _
        vbInformation, "Agent Manager - Install Success"
"""

    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"Install-{agent_slug}-{timestamp}.vbs"
    
    return StreamingResponse(
        iter([vbs_script.encode('utf-8')]),
        media_type="text/plain",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@router.get("/batch-download/zip")
async def batch_download_agents(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Download all of the user's agents as a single ZIP file with a universal install script.
    The ZIP contains:
    - agents/ folder with all agent.md files
    - install-all.vbs batch installer script that installs all agents at once
    
    This enables one-click bulk installation of entire agent collections.
    Requires authentication.
    """
    from ...config import settings
    user_id = _require_user_id(request)
    
    if settings.storage_backend == "json":
        # Mock data backend - create demo ZIP
        from ...services.mock_data_service import MockAgentData
        agents = MockAgentData.get_agents_by_author(str(user_id))
        if not agents:
            raise HTTPException(status_code=status.HTTP_204_NO_CONTENT, detail="No agents to download")
    else:
        # Fetch user's authored agents
        authored_result = await db.execute(
            select(Agent)
            .where(Agent.author_id == user_id, Agent.is_active == True)  # noqa: E712
        )
        authored_agents = list(authored_result.scalars().all())

        # Fetch user's collection agents
        from ...models import UserAgentInteraction
        coll_result = await db.execute(
            select(UserAgentInteraction).where(UserAgentInteraction.user_id == user_id)
        )
        coll_agent_ids = [i.agent_id for i in coll_result.scalars().all()]
        collection_agents = []
        if coll_agent_ids:
            coll_agents_result = await db.execute(
                select(Agent)
                .where(Agent.id.in_(coll_agent_ids), Agent.is_active == True)  # noqa: E712
            )
            collection_agents = list(coll_agents_result.scalars().all())

        # Merge, deduplicate by id
        seen = {a.id for a in authored_agents}
        agents = authored_agents + [a for a in collection_agents if a.id not in seen]
        if not agents:
            raise HTTPException(status_code=status.HTTP_204_NO_CONTENT, detail="No agents to download")
    
    # Create ZIP file in memory
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        # Add each agent's file to the ZIP
        for agent in agents:
            agent_name = agent.get("name") if isinstance(agent, dict) else agent.name
            agent_slug = agent.get("slug") if isinstance(agent, dict) else agent.slug
            agent_content = agent.get("manual") if isinstance(agent, dict) else (agent.manual or f"# {agent_name} Agent")
            
            # Add agent.md to agents/ folder in ZIP
            zf.writestr(f"agents/{agent_slug}.agent.md", agent_content)
        
        # Generate universal install-all.vbs script
        agent_slugs = [
            agent.get("slug") if isinstance(agent, dict) else agent.slug
            for agent in agents
        ]
        
        vbs_install_all = _generate_batch_install_script(agent_slugs)
        zf.writestr("install-all.vbs", vbs_install_all)
    
    # Prepare ZIP for download
    zip_buffer.seek(0)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"My-Agents-{timestamp}.zip"
    
    return StreamingResponse(
        iter([zip_buffer.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


def _generate_batch_install_script(agent_slugs: List[str]) -> str:
    """Generate a VBS script that installs all agents from the ZIP archive."""
    if not agent_slugs:
        agent_slugs = []
    
    # Generate install statements for each agent
    install_commands = []
    for slug in agent_slugs:
        install_commands.append(f'''
' Install {slug}
strAgentFile = strAgentDir & "\\{slug}.agent.md"
If objFSO.FileExists("agents\\{slug}.agent.md") Then
    objFSO.CopyFile "agents\\{slug}.agent.md", strAgentFile, True
End If''')
    
    install_section = '\n'.join(install_commands) if install_commands else """
' No agents to install
objShell.Popup "No agents found in the archive", 5, "Agent Manager", vbExclamation
"""
    
    vbs_script = f"""' Batch install script for all agents
' Extracts all agents from the ZIP and installs them at once
' Simply double-click to install your entire agent collection!

On Error Resume Next
Set objShell = CreateObject("WScript.Shell")
Set objFSO = CreateObject("Scripting.FileSystemObject")

strUserProfile = objShell.ExpandEnvironmentStrings("%USERPROFILE%")
strAgentDir = strUserProfile & "\\.copilot\\agents"
strToolsDir = strUserProfile & "\\.copilot\\tools"

' Create directories
If Not objFSO.FolderExists(strAgentDir) Then
    objFSO.CreateFolder(strAgentDir)
End If

If Not objFSO.FolderExists(strToolsDir) Then
    objFSO.CreateFolder(strToolsDir)
End If

' Get the directory where this script is running from
strScriptPath = objFSO.GetParentFolderName(WScript.ScriptFullName)
{install_section}

' Success message
intAgentCount = {len(agent_slugs)}
If intAgentCount > 0 Then
    MsgBox "✓ Installation Complete!" & vbCrLf & vbCrLf & _
            "Installed " & intAgentCount & " agent(s) to:" & vbCrLf & _
            strAgentDir & vbCrLf & vbCrLf & _
            "Next step: Restart VS Code to load all new agents", _
            vbInformation, "Agent Manager - Batch Install Success"
Else
    MsgBox "No agents were found to install.", vbExclamation, "Agent Manager"
End If
"""
    return vbs_script


@router.get("/{agent_id}/install-command")
async def get_installation_command(
    agent_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """
    Return a one-liner PowerShell command that users can copy-paste to install the agent.
    This is the fastest installation method - no downloads, no double-clicking required.
    
    Command format:
    irm 'http://backend:port/api/agents/{id}/install-script' | iex
    
    This downloads and executes the installation script in one operation.
    """
    from fastapi.responses import PlainTextResponse
    from ...config import settings
    
    # Get agent to verify it exists
    if settings.storage_backend == "json":
        from ...services.mock_data_service import MockAgentData
        agent = MockAgentData.get_agent_by_id(str(agent_id))
        if not agent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    else:
        svc = AgentService(db)
        agent = await svc.get_agent_by_id(agent_id)
        if not agent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    
    # Generate the one-liner command
    # Note: Using 172.23.96.1 will be replaced by client-side detection
    base_url = "http://${window.location.hostname}:8001"  # Placeholder for client-side replacement
    command = f"irm '{base_url}/api/agents/{agent_id}/install-script' | iex"
    
    # Return as plain text so it can be easily copied
    return PlainTextResponse(command)


@router.get("/{agent_id}/install-script")
async def get_installation_script(
    agent_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """
    Return a PowerShell installation script that can be piped directly to Invoke-Expression (iex).
    This script downloads and installs the agent without requiring file downloads.
    
    Usage: irm 'http://backend:port/api/agents/{id}/install-script' | iex
    """
    from fastapi.responses import PlainTextResponse
    from ...config import settings
    
    # Get agent
    if settings.storage_backend == "json":
        from ...services.mock_data_service import MockAgentData
        agent = MockAgentData.get_agent_by_id(str(agent_id))
        if not agent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
        agent_dict = agent
        agent_id_str = str(agent_id)
    else:
        svc = AgentService(db)
        agent = await svc.get_agent_by_id(agent_id)
        if not agent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
        agent_dict = agent
        agent_id_str = str(agent_id)
    
    agent_name = agent_dict.get("name") if isinstance(agent_dict, dict) else agent_dict.name
    agent_slug = agent_dict.get("slug") if isinstance(agent_dict, dict) else agent_dict.slug
    agent_content = agent_dict.get("manual") if isinstance(agent_dict, dict) else (agent_dict.manual or "# Agent Manual")
    
    # Generate PowerShell script for direct execution
    ps_script = f"""
# Auto-install script for: {agent_name} (ID: {agent_id_str})
# Copy-paste this into PowerShell to install

$$ProgressPreference = 'SilentlyContinue'  # Hide progress bars
$$AgentsDir = "$$env:USERPROFILE\\.copilot\\agents"
$$ToolsDir = "$$env:USERPROFILE\\.copilot\\tools"

if (-not (Test-Path $$AgentsDir)) {{
    New-Item -ItemType Directory -Force -Path $$AgentsDir | Out-Null
}}

if (-not (Test-Path $$ToolsDir)) {{
    New-Item -ItemType Directory -Force -Path $$ToolsDir | Out-Null
}}

Write-Host "Installing {agent_name}..." -ForegroundColor Cyan

$$AgentPath = Join-Path $$AgentsDir "{agent_slug}.agent.md"

# Write agent content directly
$$Content = @"
{agent_content.replace('"', '`"')}
"@

Set-Content -Path $$AgentPath -Value $$Content -Encoding UTF8
Write-Host "✓ Installed: $$AgentPath" -ForegroundColor Green

Write-Host ""
Write-Host "Installation complete!" -ForegroundColor Green
Write-Host "Next: Restart VS Code to load {agent_slug}" -ForegroundColor Yellow
"""
    
    return PlainTextResponse(ps_script)


@router.post("/analyze", status_code=status.HTTP_200_OK)
async def analyze_agent_file(
    agent_file: UploadFile = File(...),
    skill_files: Optional[List[UploadFile]] = File(default=None),
    tool_files: Optional[List[UploadFile]] = File(default=None),
):
    """
    Analyze an uploaded agent file (plus optional skill/tool files) via LLM
    and return suggested form fields.
    """
    validator = FileValidationService()
    content_bytes = await validator.validate_single_file(agent_file)
    content_text = content_bytes.decode("utf-8", errors="replace")

    # Collect skill file names and tool file names for context
    skill_names = [f.filename for f in (skill_files or []) if f and f.filename]
    tool_names  = [f.filename for f in (tool_files  or []) if f and f.filename]

    llm = LLMService()
    result = await llm.analyze_for_publish_form(
        content_text[:12000],
        filename=agent_file.filename or "",
        skill_files=skill_names,
        tool_files=tool_names,
    )
    return result


@router.post("", response_model=AgentCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_agent(
    request: Request,
    name: str = Form(..., min_length=1, max_length=255),
    description: Optional[str] = Form(default=None),
    category: Optional[str] = Form(default=None),
    repository_url: Optional[str] = Form(default=None),
    license: Optional[str] = Form(default="MIT"),
    contributors: Optional[List[str]] = Form(default=None),
    manual: Optional[str] = Form(default=None),
    allow_existing_other_user: bool = Form(default=False),
    agent_file: UploadFile = File(...),
    skill_files: Optional[List[UploadFile]] = File(default=None),
    tool_files: Optional[List[UploadFile]] = File(default=None),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new agent by uploading an agent.md file.
    User-provided description takes precedence; falls back to LLM-generated one.
    Requires authentication.
    """
    from ...config import settings
    author_id = _require_user_id(request)

    # Normalize contributors: strip blank entries
    clean_contributors = [c.strip() for c in (contributors or []) if c and c.strip()]

    # Tool/script attachments are temporarily disabled while stronger content scanning is rolled out.
    if tool_files and any((f.filename or "").strip() for f in tool_files):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tool/script attachments are temporarily disabled. Please contact the AI community for help.",
        )

    # Validate size/type/malicious-content before anything is written to disk or git.
    validator = FileValidationService()
    try:
        await validator.validate_single_file(agent_file)
        if skill_files:
            await validator.validate_files(skill_files)
        if tool_files:
            await validator.validate_files(tool_files)
    except FileValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"code": exc.code, "message": exc.message})

    # Read once for version detection, then rewind for git upload / processing.
    raw_agent_bytes = await agent_file.read()
    try:
        detected_version = _extract_version_from_text(raw_agent_bytes.decode("utf-8", errors="replace"))
    finally:
        agent_file.file.seek(0)

    duplicate_result = await db.execute(
        select(Agent.author_id)
        .where(Agent.is_active == True, func.lower(Agent.name) == name.strip().lower())  # noqa: E712
    )
    duplicate_author_ids = {str(row[0]) for row in duplicate_result.all()}
    has_same_user_duplicate = str(author_id) in duplicate_author_ids
    has_other_user_duplicate = any(aid != str(author_id) for aid in duplicate_author_ids)

    if has_other_user_duplicate and not allow_existing_other_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "DUPLICATE_NAME",
                "message": f'Agent name "{name}" already exists for another user.',
                "same_user_exists": has_same_user_duplicate,
                "has_other_user_duplicate": True,
            },
        )

    final_description = description.strip() if description and description.strip() else None
    final_manual = manual.strip() if manual and manual.strip() else None

    git_attached_files: List[dict] = []
    git_agent_path: Optional[str] = None
    git_agent_branch: Optional[str] = None
    git_skills_path: Optional[str] = None
    git_tools_path: Optional[str] = None
    author_username_for_git = str(author_id)
    author_email_for_git: Optional[str] = None

    if settings.storage_backend != "json":
        from ...models import User
        user_result = await db.execute(select(User).where(User.id == author_id))
        current_user = user_result.scalar_one_or_none()
        if current_user:
            author_username_for_git = current_user.username or current_user.email.split("@", 1)[0]
            author_email_for_git = current_user.email

    try:
        from ...services.git_catalog_service import GitCatalogService
        git_svc = GitCatalogService(db)
        agent_upload = await git_svc.upload_files(
            kind="agents",
            username=author_username_for_git,
            email=author_email_for_git,
            files=[agent_file],
            item_name=name,
        )
        git_agent_branch = agent_upload.get("branch")
        git_agent_path = agent_upload["paths"][0] if agent_upload.get("paths") else None
        if git_agent_path:
            git_attached_files.append({"name": agent_file.filename, "type": "agent", "path": git_agent_path})

        if skill_files:
            skill_upload = await git_svc.upload_files(
                kind="skills",
                username=author_username_for_git,
                email=author_email_for_git,
                files=skill_files,
                item_name=name,
            )
            for path in skill_upload.get("paths", []):
                git_attached_files.append({"name": path.rsplit("/", 1)[-1], "type": "skill", "path": path})
            git_skills_path = skill_upload.get("paths", [None])[0]

        if tool_files:
            tool_upload = await git_svc.upload_files(
                kind="scripts",
                username=author_username_for_git,
                email=author_email_for_git,
                files=tool_files,
                item_name=name,
            )
            for path in tool_upload.get("paths", []):
                git_attached_files.append({"name": path.rsplit("/", 1)[-1], "type": "script", "path": path})
            git_tools_path = tool_upload.get("paths", [None])[0]
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Git upload failed: {exc}")

    agent_file.file.seek(0)
    for upload in (skill_files or []) + (tool_files or []):
        upload.file.seek(0)

    if settings.storage_backend == "json":
        # Debug mode: skip file processing and DB, store in memory
        from ...services.mock_data_service import MockAgentData
        from ...services.mock_auth_service import MockAuthService
        user = MockAuthService.get_user_by_id(str(author_id))
        author_username = user["username"] if user else str(author_id)
        agent = MockAgentData.create_agent(
            author_id=str(author_id),
            author_username=author_username,
            name=name,
            description=final_description or name,
            manual=final_manual or "",
            category=category,
            repository_url=repository_url,
            license=license or "MIT",
            contributors=clean_contributors or None,
            attached_files=git_attached_files or None,
        )
        return AgentCreateResponse(
            agent_id=agent["id"],
            version=detected_version or "v01.01.01",
            message="Agent published successfully",
        )

    processor = FileProcessorService()
    processed = await processor.process_agent_upload(
        agent_file=agent_file,
        skills_files=skill_files,
        tool_files=tool_files,
    )

    # Prefer the user-edited description from the form; fall back to LLM result
    final_description = (description.strip() if description and description.strip()
                         else processed["description"])

    # Prefer the user-provided manual; fall back to LLM result
    final_manual = (manual.strip() if manual and manual.strip() else processed["manual"])

    explicit_version = detected_version or _extract_version_from_text(final_manual or "")

    svc = AgentService(db)
    current_version = explicit_version or "v01.01.01"

    storage_git_agent_path = (
        git_svc.storage_git_path(git_agent_branch, git_agent_path) if git_agent_path else None
    )

    existing_same_user = None
    if storage_git_agent_path:
        # The git-catalog sync pass (triggered by the upload_files() call above)
        # may have already created/updated an Agent row for this exact git path
        # earlier in this same request. Reuse it instead of creating a duplicate
        # "phantom" agent card for the same publish.
        sync_result = await db.execute(
            select(Agent).where(Agent.source_git_path == storage_git_agent_path)
        )
        existing_same_user = sync_result.scalar_one_or_none()

    if existing_same_user is None and has_same_user_duplicate:
        existing_result = await db.execute(
            select(Agent)
            .where(
                Agent.is_active == True,  # noqa: E712
                Agent.author_id == author_id,
                func.lower(Agent.name) == name.strip().lower(),
            )
            .order_by(Agent.updated_at.desc())
            .limit(1)
        )
        existing_same_user = existing_result.scalar_one_or_none()

    if existing_same_user:
        agent = await svc.update_agent(
            agent_id=existing_same_user.id,
            name=name,
            description=final_description,
            manual=final_manual,
            category=category,
            repository_url=repository_url,
            contributors=clean_contributors or None,
            attached_files=git_attached_files or None,
            source_git_path=storage_git_agent_path,
            source_branch=git_agent_branch,
            agent_file_path=git_agent_path or processed.get("agent_file_path"),
            skills_file_path=(
                git_skills_path
                or processed.get("skills_file_path")
                or processed.get("skills_folder_name")
            ),
            tools_file_path=git_tools_path,
            version_number=explicit_version,
        )
        # If version wasn't present in file/manual, backend generated next version.
        if not explicit_version:
            version_result = await db.execute(
                select(AgentVersion.version_number)
                .where(AgentVersion.agent_id == existing_same_user.id)
                .order_by(AgentVersion.created_at.desc())
                .limit(1)
            )
            current_version = version_result.scalar_one_or_none() or "v01.01.01"
    else:
        agent = await svc.create_agent(
            author_id=author_id,
            name=name,
            description=final_description,
            manual=final_manual,
            category=category,
            repository_url=repository_url,
            license=license or "MIT",
            contributors=clean_contributors or None,
            attached_files=git_attached_files or None,
            agent_file_path=git_agent_path or processed.get("agent_file_path"),
            skills_file_path=(
                git_skills_path
                or processed.get("skills_file_path")
                or processed.get("skills_folder_name")
            ),
            tools_file_path=(
                git_tools_path
                or processed.get("tools_file_path")
                or processed.get("tools_folder_name")
            ),
            initial_version=current_version,
            source_branch=git_agent_branch,
        )

    if git_agent_path:
        agent.source_kind = "agents"
        agent.source_git_path = storage_git_agent_path
        agent.source_branch = git_agent_branch
        await db.commit()

    return AgentCreateResponse(
        agent_id=agent.id,
        version=current_version,
        message="Agent published successfully",
    )


@router.put("/{agent_id}", response_model=AgentResponse)
async def update_agent(
    agent_id: uuid.UUID,
    request: Request,
    update_data: AgentUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Update agent metadata. Only the agent's author may do this.
    Requires authentication.
    """
    from ...config import settings
    user_id = _require_user_id(request)

    if settings.storage_backend == "json":
        from ...services.mock_data_service import MockAgentData
        existing = MockAgentData.get_agent_by_id(str(agent_id))
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
        if str(user_id) != str(existing["author_id"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not the author of this agent")
        updated = MockAgentData.update_agent(
            str(agent_id),
            name=update_data.name,
            description=update_data.description,
            category=update_data.category,
            repository_url=update_data.repository_url,
            maturity_status=update_data.maturity_status,
        )
        return updated

    svc = AgentService(db)
    existing = await svc.get_agent_by_id(agent_id)
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    existing_author_id = (
        existing["author"]["id"]
        if isinstance(existing, dict)
        else str(existing.author_id)
    )
    if str(user_id) != str(existing_author_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not the author of this agent")

    updated = await svc.update_agent(
        agent_id=agent_id,
        name=update_data.name,
        description=update_data.description,
        category=update_data.category,
        repository_url=update_data.repository_url,
        maturity_status=update_data.maturity_status,
    )
    return updated


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(
    agent_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Soft-delete an agent. Only the agent's author may do this.
    Requires authentication.
    """
    from ...config import settings
    user_id = _require_user_id(request)

    if settings.storage_backend == "json":
        from ...services.mock_data_service import MockAgentData
        existing = MockAgentData.get_agent_by_id(str(agent_id))
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
        if str(user_id) != str(existing["author_id"]):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not the author of this agent")
        MockAgentData.delete_agent(str(agent_id))
        return

    svc = AgentService(db)
    existing = await svc.get_agent_by_id(agent_id)
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    existing_author_id = (
        existing["author"]["id"]
        if isinstance(existing, dict)
        else str(existing.author_id)
    )
    if str(user_id) != str(existing_author_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not the author of this agent")

    await svc.delete_agent(agent_id)


@router.get("/{agent_id}/versions")
async def list_agent_versions(
    agent_id: uuid.UUID,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """
    Return paginated version history for an agent (T082).
    """
    svc = AgentService(db)
    agent = await svc.get_agent_by_id(agent_id)
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    vsvc = VersioningService(db)
    return await vsvc.list_versions(agent_id=agent_id, page=page, limit=limit)


@router.post("/{agent_id}/version/{version}/rollback", response_model=AgentVersionResponse)
async def rollback_agent_version(
    agent_id: uuid.UUID,
    version: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Set a specific version as the active version, archiving all others (T083).
    Only the agent's author may do this. Requires authentication.
    """
    user_id = _require_user_id(request)
    svc = AgentService(db)
    agent = await svc.get_agent_by_id(agent_id)
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    author_id = (
        agent["author"]["id"] if isinstance(agent, dict) else str(agent.author_id)
    )
    if str(user_id) != str(author_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not the author of this agent")

    vsvc = VersioningService(db)
    rolled_back = await vsvc.rollback_to_version(agent_id=agent_id, version_number=version)
    if not rolled_back:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Version '{version}' not found")
    return rolled_back


# =============================================================================
# Comments endpoints
# =============================================================================

@router.post("/{agent_id}/like")
async def toggle_like(
    agent_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Toggle like/unlike for the authenticated user on an agent."""
    from ...config import settings
    user_id = _require_user_id(request)

    if settings.storage_backend == "json":
        from ...services.mock_data_service import MockAgentData
        result = MockAgentData.toggle_like(str(agent_id), str(user_id))
        if result is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
        return result

    # SQLite / PostgreSQL path
    agent_result = await db.execute(
        select(Agent).where(Agent.id == agent_id, Agent.is_active == True)  # noqa: E712
    )
    agent = agent_result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    from ...models import UserAgentInteraction
    interaction_result = await db.execute(
        select(UserAgentInteraction).where(
            UserAgentInteraction.user_id == user_id,
            UserAgentInteraction.agent_id == agent_id,
        )
    )
    interaction = interaction_result.scalar_one_or_none()

    if interaction and interaction.is_favorite:
        # Unlike
        interaction.is_favorite = False
        agent.like_count = max(0, (agent.like_count or 0) - 1)
        liked = False
    elif interaction:
        # Re-like existing interaction
        interaction.is_favorite = True
        agent.like_count = (agent.like_count or 0) + 1
        liked = True
    else:
        # First interaction
        interaction = UserAgentInteraction(
            user_id=user_id,
            agent_id=agent_id,
            is_favorite=True,
        )
        db.add(interaction)
        agent.like_count = (agent.like_count or 0) + 1
        liked = True

    await db.commit()
    return {"is_favorite": liked, "like_count": agent.like_count}


@router.post("/{agent_id}/add", status_code=status.HTTP_201_CREATED)
async def add_agent_to_collection(
    agent_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Add an agent to the current user's collection (My Agents).
    Creates a UserAgentInteraction record tracking that the user has added this agent.
    Requires authentication.
    """
    from ...config import settings
    user_id = _require_user_id(request)
    
    if settings.storage_backend == "json":
        # Mock data - add to collection
        from ...services.mock_data_service import MockAgentData
        agent = MockAgentData.get_agent_by_id(str(agent_id))
        if not agent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
        MockAgentData.add_to_collection(str(user_id), str(agent_id))
        return {"message": f"Agent '{agent.get('name', 'Agent')}' added to your collection"}

    # Verify agent exists
    agent_check = await db.execute(
        select(Agent).where(Agent.id == agent_id, Agent.is_active == True)  # noqa: E712
    )
    if not agent_check.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    # Check if already added (upsert behavior)
    from ...models import UserAgentInteraction
    existing = await db.execute(
        select(UserAgentInteraction).where(
            UserAgentInteraction.user_id == user_id,
            UserAgentInteraction.agent_id == agent_id,
        )
    )
    
    if existing.scalar_one_or_none():
        # Already added - just return success
        return {"message": "Agent already in your collection"}
    
    # Create new interaction record
    interaction = UserAgentInteraction(
        user_id=user_id,
        agent_id=agent_id,
        is_favorite=False,
        installed_at=datetime.utcnow(),
    )
    db.add(interaction)
    await db.commit()
    
    return {"message": "Agent added to your collection"}


@router.delete("/{agent_id}/remove", status_code=status.HTTP_200_OK)
async def remove_agent_from_collection(
    agent_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Remove an agent from the current user's collection.
    Only removes the UserAgentInteraction record — the agent itself is not deleted.
    """
    from ...config import settings
    user_id = _require_user_id(request)

    if settings.storage_backend == "json":
        return {"message": "Removed from collection"}

    from ...models import UserAgentInteraction
    result = await db.execute(
        select(UserAgentInteraction).where(
            UserAgentInteraction.user_id == user_id,
            UserAgentInteraction.agent_id == agent_id,
        )
    )
    interaction = result.scalar_one_or_none()
    if interaction:
        await db.delete(interaction)
        await db.commit()

    return {"message": "Removed from collection"}


@router.get("/{agent_id}/comments", response_model=List[CommentResponse])
async def list_comments(
    agent_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Return all comments for an agent, newest first."""
    from ...config import settings
    if settings.storage_backend == "json":
        from ...services.mock_data_service import MockAgentData
        return MockAgentData.get_comments(str(agent_id))

    result = await db.execute(
        select(AgentComment)
        .where(AgentComment.agent_id == agent_id)
        .options(selectinload(AgentComment.author))
        .order_by(AgentComment.created_at.desc())
    )
    comments = result.scalars().all()
    return [
        CommentResponse(
            id=c.id,
            agent_id=c.agent_id,
            content=c.content,
            created_at=c.created_at,
            author_username=c.author.username or c.author.email if c.author else None,
        )
        for c in comments
    ]


@router.post("/{agent_id}/comments", response_model=CommentResponse, status_code=status.HTTP_201_CREATED)
async def create_comment(
    agent_id: uuid.UUID,
    request: Request,
    body: CommentCreate,
    db: AsyncSession = Depends(get_db),
):
    """Post a comment on an agent. Requires authentication."""
    from ...config import settings
    user_id = _require_user_id(request)

    if settings.storage_backend == "json":
        from ...services.mock_data_service import MockAgentData
        from ...services.mock_auth_service import MockAuthService
        if not MockAgentData.get_agent_by_id(str(agent_id)):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
        # Try mock store first; fall back to username in JWT claim (survives backend restarts)
        user = MockAuthService.get_user_by_id(str(user_id))
        if user:
            author_username = user["username"]
        else:
            auth_header = request.headers.get("Authorization", "")
            try:
                payload = decode_access_token(auth_header.split(" ", 1)[1])
                author_username = payload.get("username") or str(user_id)
            except Exception:
                author_username = str(user_id)
        return MockAgentData.add_comment(str(agent_id), str(user_id), author_username, body.content.strip())

    # Verify agent exists
    agent_check = await db.execute(
        select(Agent).where(Agent.id == agent_id, Agent.is_active == True)  # noqa: E712
    )
    if not agent_check.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    comment = AgentComment(
        agent_id=agent_id,
        user_id=user_id,
        content=body.content.strip(),
    )
    db.add(comment)
    await db.commit()
    await db.refresh(comment)

    # Load author for response
    result = await db.execute(
        select(AgentComment)
        .where(AgentComment.id == comment.id)
        .options(selectinload(AgentComment.author))
    )
    comment = result.scalar_one()
    return CommentResponse(
        id=comment.id,
        agent_id=comment.agent_id,
        content=comment.content,
        created_at=comment.created_at,
        author_username=comment.author.username or comment.author.email if comment.author else None,
    )


