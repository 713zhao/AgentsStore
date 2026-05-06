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
import io
import json as _json
import zipfile
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.orm import selectinload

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
    Download agent as ZIP with proper folder structure.
    Structure:
      agent-name.md           -> extract to %USERPROFILE%\.copilot\agents\
      tools/                  -> extract to %USERPROFILE%\.copilot\tools\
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

    # Create ZIP in memory
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        # Add agent.md
        agent_filename = f"{agent['slug']}.agent.md" if isinstance(agent, dict) else f"{agent.slug}.agent.md"
        agent_content = agent.get("manual") if isinstance(agent, dict) else (agent.manual or "")
        zf.writestr(f"agents/{agent_filename}", agent_content)

        # Add any attached tool files (metadata only — we don't have actual file contents)
        # For now, add an instruction file
        attached = agent.get("attached_files") if isinstance(agent, dict) else (agent.attached_files or "[]")
        if isinstance(attached, str):
            try:
                attached_list = _json.loads(attached)
            except:
                attached_list = []
        else:
            attached_list = attached or []
        
        tool_files = [f for f in attached_list if f.get("type") == "tool"]
        if tool_files:
            tool_info = "# Tool Files Reference\n\n"
            for tool in tool_files:
                tool_info += f"- **{tool.get('name', 'unknown')}** → place in `.copilot/tools/{tool.get('name', '')}`\n"
            zf.writestr("tools/README.txt", tool_info)

        # Add installation instructions
        agent_name = agent.get("name") if isinstance(agent, dict) else agent.name
        instruction = f"""Installation Instructions for {agent_name}

1. Extract this ZIP file to any temporary location

2. Copy the agent file:
   - Move 'agents/{agent_filename}' to: %USERPROFILE%\.copilot\agents\

3. Copy tool files (if any):
   - Move any files from 'tools/' folder to: %USERPROFILE%\.copilot\tools\

4. Restart VS Code

The agent will now be available in your Copilot customizations.
"""
        zf.writestr("INSTALL.txt", instruction)

    zip_buffer.seek(0)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"{agent['slug'] if isinstance(agent, dict) else agent.slug}-{timestamp}.zip"
    
    return StreamingResponse(
        iter([zip_buffer.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/{agent_id}")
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
        if agent_file.filename:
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

    processor = FileProcessorService()
    processed = await processor.process_agent_upload(agent_file, skills_file)

    # Prefer the user-edited description from the form; fall back to LLM result
    final_description = (description.strip() if description and description.strip()
                         else processed["description"])

    # Prefer the user-provided manual; fall back to LLM result
    final_manual = (manual.strip() if manual and manual.strip() else processed["manual"])

    svc = AgentService(db)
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
        skills_file_path=processed["skills_file_path"],
    )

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


