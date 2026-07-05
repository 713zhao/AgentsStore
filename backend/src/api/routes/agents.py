"""
Agent API endpoints (T042, T043) — Discovery phase
GET /api/agents            - paginated list with search/filter
GET /api/agents/{agent_id} - full agent + versions
POST /api/agents           - create agent with file upload (T070)
PUT  /api/agents/{agent_id} - update agent / upload new version (T072)
DELETE /api/agents/{agent_id} - soft-delete agent (T073)
"""
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File, Form, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional
import json as _json
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.orm import selectinload
import io
import zipfile

from ...database import get_db
from ...models import Agent, AgentComment
from ...services.agent_service import AgentService
from ...services.file_processor import FileProcessorService
from ...services.file_validator import FileValidationService
from ...services.versioning_service import VersioningService
from ...services.llm_service import LLMService
from ...schemas import AgentListResponse, AgentDetailResponse, AgentCreateResponse, AgentResponse, AgentUpdateRequest, AgentVersionResponse, CommentCreate, CommentResponse
from ...security.jwt_handler import decode_access_token

router = APIRouter()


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

    count_result = await db.execute(
        select(Agent).where(Agent.author_id == user_id, Agent.is_active == True)  # noqa: E712
    )
    all_agents = count_result.scalars().all()
    total = len(all_agents)

    result = await db.execute(
        select(Agent)
        .where(Agent.author_id == user_id, Agent.is_active == True)  # noqa: E712
        .options(selectinload(Agent.author))
        .offset(offset)
        .limit(limit)
    )
    agents = result.scalars().all()
    return AgentListResponse(agents=list(agents), total=total, page=page, limit=limit)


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


@router.get("/check-folder-name")
async def check_folder_name(
    folder_type: str = Query(..., pattern="^(skill|tool)$", description="Type: 'skill' or 'tool'"),
    folder_name: str = Query(..., min_length=1, max_length=255, description="Folder name to check"),
    db: AsyncSession = Depends(get_db),
):
    """
    Check if a skill or tool folder name already exists in the database.
    Returns { exists: true/false }
    """
    from ...config import settings
    from ...models import AgentVersion
    
    if settings.storage_backend == "json":
        # In mock mode, always return false
        return {"exists": False}
    
    try:
        # Check all active agent versions for this folder name
        if folder_type == "skill":
            result = await db.execute(
                select(AgentVersion).where(
                    AgentVersion.skills_file_path.ilike(f'%"{folder_name}"%')
                )
            )
        else:  # tool
            result = await db.execute(
                select(AgentVersion).where(
                    AgentVersion.tools_file_path.ilike(f'%"{folder_name}"%')
                )
            )
        
        version = result.scalar_one_or_none()
        return {"exists": version is not None}
    except Exception as e:
        print(f"Error checking folder name: {e}")
        return {"exists": False}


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
    Download agent as a ZIP file containing:
    - agent.md (main agent file)
    - skills.md (if available)
    - tools.md (if available)
    - install.vbs (one-click installer script)
    
    Users can:
    1. Extract the ZIP anywhere
    2. Double-click install.vbs to auto-install all files to .copilot
    
    Or alternatively, download as VBS-only by adding ?format=vbs query param.
    """
    from ...config import settings
    import os
    
    # Get agent with version info
    if settings.storage_backend == "json":
        from ...services.mock_data_service import MockAgentData
        agent = MockAgentData.get_agent_by_id(str(agent_id))
        if not agent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
        agent_dict = agent
        agent_slug = agent_dict.get("slug", "unknown")
        agent_name = agent_dict.get("name", "Unknown Agent")
        agent_manual = agent_dict.get("manual", "# Agent\n\nNo manual provided.")
        skills_content = None
    else:
        svc = AgentService(db)
        agent = await svc.get_agent_by_id(agent_id)
        if not agent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
        
        # Handle both dict and object formats
        if isinstance(agent, dict):
            agent_dict = agent
            agent_slug = agent_dict.get("slug", "unknown")
            agent_name = agent_dict.get("name", "Unknown Agent")
            agent_manual = agent_dict.get("manual", "# Agent\n\nNo manual provided.")
            skills_content = None
        else:
            agent_slug = agent.slug
            agent_name = agent.name
            agent_manual = agent.manual or "# Agent\n\nNo manual provided."
            
            # Try to read skill and tool files from latest version if available
            skills_files = []
            tools_files = []
            if agent.versions and len(agent.versions) > 0:
                latest_version = agent.versions[-1]
                base_dir = settings.agent_files_dir
                
                # Parse skills_file_path (JSON array of folder names)
                if latest_version.skills_file_path:
                    try:
                        skills_folders = _json.loads(latest_version.skills_file_path)
                        if isinstance(skills_folders, list):
                            for folder_name in skills_folders:
                                if folder_name:
                                    skills_folder_path = os.path.join(base_dir, "skills", folder_name)
                                    if os.path.isdir(skills_folder_path):
                                        # Read all files in this folder (1 level deep)
                                        for filename in os.listdir(skills_folder_path):
                                            file_path = os.path.join(skills_folder_path, filename)
                                            if os.path.isfile(file_path):
                                                try:
                                                    with open(file_path, 'r', encoding='utf-8') as f:
                                                        content = f.read()
                                                        skills_files.append((filename, content))
                                                except Exception as e:
                                                    print(f"Warning: Could not read skills file {file_path}: {e}")
                    except Exception as e:
                        print(f"Warning: Could not parse skills_file_path: {e}")
                
                # Parse tools_file_path (JSON array of folder names)
                if latest_version.tools_file_path:
                    try:
                        tools_folders = _json.loads(latest_version.tools_file_path)
                        if isinstance(tools_folders, list):
                            for folder_name in tools_folders:
                                if folder_name:
                                    tools_folder_path = os.path.join(base_dir, "tools", folder_name)
                                    if os.path.isdir(tools_folder_path):
                                        # Read all files in this folder (1 level deep)
                                        for filename in os.listdir(tools_folder_path):
                                            file_path = os.path.join(tools_folder_path, filename)
                                            if os.path.isfile(file_path):
                                                try:
                                                    with open(file_path, 'rb') as f:
                                                        content = f.read()
                                                        tools_files.append((filename, content))
                                                except Exception as e:
                                                    print(f"Warning: Could not read tools file {file_path}: {e}")
                    except Exception as e:
                        print(f"Warning: Could not parse tools_file_path: {e}")
            
            # Keep skills_content for VBS script (first skill file if available)
            skills_content = skills_files[0][1] if skills_files else None
    
    # Create ZIP in memory with agent files and installer
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        # Add agent.md
        zf.writestr(f"{agent_slug}.agent.md", agent_manual)
        
        # Add all skill files (if available)
        if isinstance(agent, dict):
            skills_files = []
            tools_files = []
        
        for filename, content in skills_files:
            zf.writestr(f"skills/{filename}", content)
        
        # Add all tool files (if available)
        for filename, content in tools_files:
            zf.writestr(f"tools/{filename}", content)
        
        # Generate and add install.vbs
        vbs_script = _generate_vbs_installer(agent_name, agent_slug, agent_manual, 
                                             skills_files, tools_files)
        zf.writestr("install.vbs", vbs_script)
        
        # Add README for user instructions
        skills_count = len(skills_files)
        tools_count = len(tools_files)
        
        skills_section = ""
        if skills_count > 0:
            skills_section = "\n".join([f"- skills/{f[0]} → %USERPROFILE%\\.copilot\\agents\\skills\\" 
                                       for f in skills_files])
            skills_section = "- Skill files:\n  " + skills_section + "\n"
        
        tools_section = ""
        if tools_count > 0:
            tools_section = "\n".join([f"- tools/{f[0]} → %USERPROFILE%\\.copilot\\agents\\tools\\" 
                                      for f in tools_files])
            tools_section = "- Tool files:\n  " + tools_section + "\n"
        
        readme = f"""# {agent_name} Installation

## Quick Install (Recommended)
1. Extract this ZIP to a folder
2. Double-click **install.vbs**
3. Click OK on the success message
4. Restart VS Code - your agent is ready!

## What gets installed
- {agent_slug}.agent.md → %USERPROFILE%\\.copilot\\agents\\
{skills_section}{tools_section}

## Manual Installation (if needed)
Copy the files to: %USERPROFILE%\\.copilot\\agents\\

Then restart VS Code.

## Troubleshooting
- If the .vbs won't run: Right-click → "Run as Administrator"
- If VS Code doesn't show the agent: Restart VS Code completely
- Check: %USERPROFILE%\\.copilot\\agents\\{agent_slug}.agent.md exists
"""
        zf.writestr("README.txt", readme)
    
    # Prepare ZIP for download
    zip_buffer.seek(0)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"Install-{agent_slug}-{timestamp}.zip"
    
    return StreamingResponse(
        iter([zip_buffer.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )




def _generate_vbs_installer(agent_name: str, agent_slug: str, agent_content: str, 
                             skills_files: Optional[List[tuple]] = None, 
                             tools_files: Optional[List[tuple]] = None) -> str:
    """
    Generate a robust VBS installation script that:
    1. Creates .copilot/agents folder with subfolder structure if needed
    2. Installs agent.md file
    3. Installs all skill files (in skills/ subdirectory)
    4. Installs all tool files (in tools/ subdirectory)
    5. Shows success message
    6. Handles errors gracefully
    
    Args:
        agent_name: Display name of the agent
        agent_slug: Agent identifier
        agent_content: Agent markdown content
        skills_files: List of (filename, content) tuples for skill files
        tools_files: List of (filename, content) tuples for tool files
    """
    if skills_files is None:
        skills_files = []
    if tools_files is None:
        tools_files = []
    
    # Escape content for VBS string literals
    def escape_vbs(text: str) -> str:
        """Escape text for VBS string literals."""
        return text.replace('"', '""')
    
    # Generate VBS code for agent file
    agent_lines = agent_content.split('\n') if agent_content else []
    agent_write_lines = []
    for line in agent_lines:
        escaped = escape_vbs(line)
        # Handle long lines by splitting them
        if len(escaped) > 240:  # VBS line length limit
            chunks = [escaped[i:i+240] for i in range(0, len(escaped), 240)]
            for chunk in chunks:
                agent_write_lines.append(f'    objFile.WriteLine("{chunk}")')
        else:
            agent_write_lines.append(f'    objFile.WriteLine("{escaped}")')
    
    agent_write_content = '\n'.join(agent_write_lines) if agent_write_lines else '    objFile.WriteLine("")'
    
    # Generate VBS code for skill files
    skills_setup = ""
    skills_write = ""
    if skills_files:
        for filename, content in skills_files:
            safe_filename = escape_vbs(filename)
            skills_setup += f'strSkillFile = strSkillsDir & "\\{safe_filename}"\n    '
            
            skill_lines = content.split('\n') if isinstance(content, str) else []
            skill_write_lines = []
            for line in skill_lines:
                escaped = escape_vbs(line)
                if len(escaped) > 240:
                    chunks = [escaped[i:i+240] for i in range(0, len(escaped), 240)]
                    for chunk in chunks:
                        skill_write_lines.append(f'    objSkillFile.WriteLine("{chunk}")')
                else:
                    skill_write_lines.append(f'    objSkillFile.WriteLine("{escaped}")')
            
            skill_write_content = '\n'.join(skill_write_lines)
            skills_write += f"""
' Write skill file: {safe_filename}
Set objSkillFile = objFSO.CreateTextFile(strSkillFile, True)
{skill_write_content}
objSkillFile.Close()
"""
    
    # Generate VBS code for tool files
    tools_setup = ""
    tools_write = ""
    if tools_files:
        for filename, content in tools_files:
            safe_filename = escape_vbs(filename)
            tools_setup += f'strToolFile = strToolsDir & "\\{safe_filename}"\n    '
            
            tool_lines = content.split('\n') if isinstance(content, str) else []
            tool_write_lines = []
            for line in tool_lines:
                escaped = escape_vbs(line)
                if len(escaped) > 240:
                    chunks = [escaped[i:i+240] for i in range(0, len(escaped), 240)]
                    for chunk in chunks:
                        tool_write_lines.append(f'    objToolFile.WriteLine("{chunk}")')
                else:
                    tool_write_lines.append(f'    objToolFile.WriteLine("{escaped}")')
            
            tool_write_content = '\n'.join(tool_write_lines)
            tools_write += f"""
' Write tool file: {safe_filename}
Set objToolFile = objFSO.CreateTextFile(strToolFile, True)
{tool_write_content}
objToolFile.Close()
"""
    
    # Build directory creation code
    mkdir_skills = ""
    mkdir_tools = ""
    if skills_files:
        mkdir_skills = """
' Create skills subdirectory
If Not objFSO.FolderExists(strSkillsDir) Then
    objFSO.CreateFolder(strSkillsDir)
End If
"""
    
    if tools_files:
        mkdir_tools = """
' Create tools subdirectory
If Not objFSO.FolderExists(strToolsDir) Then
    objFSO.CreateFolder(strToolsDir)
End If
"""
    
    # Build VBS script using concatenation to avoid f-string backslash issues
    vbs_script = f"""' Auto-install script for: {agent_name}
' Generated by Agent Manager
' Simply double-click to install - no PowerShell needed!

On Error Resume Next

Set objShell = CreateObject("WScript.Shell")
Set objFSO = CreateObject("Scripting.FileSystemObject")

' Get user profile directory
strUserProfile = objShell.ExpandEnvironmentStrings("%USERPROFILE%")
strAgentDir = strUserProfile & "\\.copilot\\agents"
strSkillsDir = strAgentDir & "\\skills"
strToolsDir = strAgentDir & "\\tools"
strAgentFile = strAgentDir & "\\{agent_slug}.agent.md"

' Create agent directory if it doesn't exist
If Not objFSO.FolderExists(strAgentDir) Then
    On Error Resume Next
    objFSO.CreateFolder(strAgentDir)
    On Error GoTo 0
    If Err.Number <> 0 Then
        MsgBox "Error creating agent directory: " & strAgentDir & vbCrLf & "Please run as Administrator.", vbCritical, "Installation Failed"
        WScript.Quit 1
    End If
End If
{mkdir_skills}{mkdir_tools}
' Write agent content
On Error Resume Next
Set objFile = objFSO.CreateTextFile(strAgentFile, True)
If Err.Number <> 0 Then
    MsgBox "Error creating agent file. Please check permissions." & vbCrLf & "Try running as Administrator.", vbCritical, "Installation Failed"
    WScript.Quit 1
End If
On Error GoTo 0

{agent_write_content}
objFile.Close()
{skills_write}{tools_write}
' Verify installation
If objFSO.FileExists(strAgentFile) Then
    strMessage = "Installation Complete!" & vbCrLf & vbCrLf & _
                 "Agent installed successfully:" & vbCrLf & _
                 strAgentFile & vbCrLf & vbCrLf & _
                 "Files installed: {len(skills_files)} skill(s), {len(tools_files)} tool(s)" & vbCrLf & vbCrLf & _
                 "Next: Restart VS Code to load {agent_slug}"
    MsgBox strMessage, vbInformation, "Agent Manager - Success"
    intResult = 0
Else
    MsgBox "Installation verification failed. File not found." & vbCrLf & strAgentFile, vbCritical, "Installation Failed"
    intResult = 1
End If

WScript.Quit intResult
"""
    return vbs_script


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
    agent_file: Optional[UploadFile] = File(default=None),
    skill_files: Optional[List[UploadFile]] = File(default=None),
    tool_files: Optional[List[UploadFile]] = File(default=None),
):
    """
    Analyze an uploaded agent file (plus optional skill/tool files) via LLM
    and return suggested form fields. Agent file is optional.
    """
    validator = FileValidationService()
    
    # Agent file is optional
    content_text = ""
    if agent_file:
        content_bytes = await validator.validate_single_file(agent_file)
        content_text = content_bytes.decode("utf-8", errors="replace")

    # Collect skill file names and tool file names for context
    skill_names = [f.filename for f in (skill_files or []) if f and f.filename]
    tool_names  = [f.filename for f in (tool_files  or []) if f and f.filename]

    llm = LLMService()
    result = await llm.analyze_for_publish_form(
        content_text[:12000],
        filename=agent_file.filename if agent_file else "",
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
    agent_file: Optional[UploadFile] = File(default=None),
    skill_files: Optional[List[UploadFile]] = File(default=None),
    tool_files: Optional[List[UploadFile]] = File(default=None),
    skill_folder_name_override: Optional[str] = Form(default=None, description="Override skill folder name if user renamed it"),
    tool_folder_name_override: Optional[str] = Form(default=None, description="Override tool folder name if user renamed it"),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new agent by uploading files (agent, skill, and/or tool files).
    At least one file type must be provided (agent_file, skill_files, or tool_files).
    User-provided description takes precedence; falls back to LLM-generated one.
    Requires authentication.
    """
    from ...config import settings
    
    # Validate: at least one file must be provided
    if not agent_file and (not skill_files or len(skill_files) == 0) and (not tool_files or len(tool_files) == 0):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one file (agent_file, skill_files, or tool_files) must be provided"
        )
    
    author_id = _require_user_id(request)

    # Normalize contributors: strip blank entries
    clean_contributors = [c.strip() for c in (contributors or []) if c and c.strip()]

    final_description = description.strip() if description and description.strip() else None
    final_manual = manual.strip() if manual and manual.strip() else None

    if settings.storage_backend == "json":
        # Debug mode: skip file processing and DB, store in memory
        from ...services.mock_data_service import MockAgentData
        from ...services.mock_auth_service import MockAuthService
        user = MockAuthService.get_user_by_id(str(author_id))
        author_username = user["username"] if user else str(author_id)
        # Build attached_files list from uploaded filenames
        _skill_names = [f.filename for f in (skill_files or []) if f and f.filename]
        _tool_names  = [f.filename for f in (tool_files  or []) if f and f.filename]
        _attached: List[dict] = []
        if agent_file and agent_file.filename:
            _attached.append({"name": agent_file.filename, "type": "agent", "path": f".github/agents/{agent_file.filename}"})
        for fn in _skill_names:
            _attached.append({"name": fn, "type": "skill", "path": f".github/skills/{fn}"})
        for fn in _tool_names:
            _attached.append({"name": fn, "type": "tool", "path": f".github/tools/{fn}"})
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
            attached_files=_attached or None,
        )
        return AgentCreateResponse(
            agent_id=agent["id"],
            version="1.0.0",
            message="Agent published successfully",
        )

    from ...config import settings
    
    processor = FileProcessorService()
    
    # Extract skill folder name from first skill file's path (or use override)
    skill_folder_name = skill_folder_name_override
    if not skill_folder_name and skill_files and len(skill_files) > 0:
        # skill_files[0].filename contains the path like "folder_name/file.md" from webkitdirectory
        first_skill_path = skill_files[0].filename if hasattr(skill_files[0], 'filename') else None
        if first_skill_path and '/' in first_skill_path:
            skill_folder_name = first_skill_path.split('/')[0]
    
    # Extract tool folder name from first tool file's path (or use override)
    tool_folder_name = tool_folder_name_override
    if not tool_folder_name and tool_files and len(tool_files) > 0:
        # tool_files[0].filename contains the path like "folder_name/file.ext" from webkitdirectory
        first_tool_path = tool_files[0].filename if hasattr(tool_files[0], 'filename') else None
        if first_tool_path and '/' in first_tool_path:
            tool_folder_name = first_tool_path.split('/')[0]
    
    processed = await processor.process_agent_upload(
        agent_file=agent_file,
        skills_files=skill_files,
        skill_folder_name=skill_folder_name,
        tool_files=tool_files,
        tool_folder_name=tool_folder_name,
        agent_files_dir=settings.agent_files_dir,
    )

    # Prefer the user-edited description from the form; fall back to LLM result
    final_description = (description.strip() if description and description.strip()
                         else processed["description"])

    # Prefer the user-provided manual; fall back to LLM result
    final_manual = (manual.strip() if manual and manual.strip() else processed["manual"])

    svc = AgentService(db)
    try:
        agent = await svc.create_agent(
            author_id=author_id,
            name=name,
            description=final_description,
            manual=final_manual,
            category=category,
            repository_url=repository_url,
            license=license or "MIT",
            contributors=clean_contributors or None,
            agent_file_path=processed["agent_file_path"],
            skills_file_paths=[processed["skills_folder_name"]] if processed.get("skills_folder_name") else None,
            tools_file_paths=[processed["tools_folder_name"]] if processed.get("tools_folder_name") else None,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    return AgentCreateResponse(
        agent_id=agent.id,
        version="1.0.0",
        message="Agent created successfully",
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

    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Like feature requires database")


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


