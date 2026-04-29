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
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional

import json as _json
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
    
    if settings.debug:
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
    user_id = _require_user_id(request)
    limit = min(limit, 100)
    offset = (page - 1) * limit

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
):
    """
    Analyze an uploaded agent file via LLM and return suggested form fields.

    Returns:
        name, description, category, is_valid_vscode_agent, validation_message
    """
    validator = FileValidationService()
    content_bytes = await validator.validate_single_file(agent_file)
    content_text = content_bytes.decode("utf-8", errors="replace")

    llm = LLMService()
    result = await llm.analyze_for_publish_form(
        content_text[:12000],
        filename=agent_file.filename or "",
    )  # cap to ~12K chars for token budget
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
    skills_file: Optional[UploadFile] = File(default=None),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new agent by uploading an agent.md file.
    User-provided description takes precedence; falls back to LLM-generated one.
    Requires authentication.
    """
    author_id = _require_user_id(request)

    processor = FileProcessorService()
    processed = await processor.process_agent_upload(agent_file, skills_file)

    # Prefer the user-edited description from the form; fall back to LLM result
    final_description = (description.strip() if description and description.strip()
                         else processed["description"])

    # Prefer the user-provided manual; fall back to LLM result
    final_manual = (manual.strip() if manual and manual.strip() else processed["manual"])

    # Normalize contributors: strip blank entries
    clean_contributors = [c.strip() for c in (contributors or []) if c and c.strip()]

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
    user_id = _require_user_id(request)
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
    user_id = _require_user_id(request)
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

@router.get("/{agent_id}/comments", response_model=List[CommentResponse])
async def list_comments(
    agent_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Return all comments for an agent, newest first."""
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
    user_id = _require_user_id(request)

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
