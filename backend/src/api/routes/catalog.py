"""Git-backed catalog API routes."""
import io
import re
import uuid
import zipfile
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...config import settings
from ...database import get_db
from ...models import Agent, CatalogItem, CatalogItemComment, CatalogItemLike, User
from ...schemas import CatalogCommentResponse, CatalogListResponse, CatalogUploadResponse, LikeRequest, LikeResponse
from ...security.jwt_handler import decode_access_token
from ...services.file_validator import FileValidationError, FileValidationService
from ...services.git_catalog_service import CATALOG_KINDS, GitCatalogService

router = APIRouter()


def _require_user_id(request: Request) -> uuid.UUID:
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(auth.split(" ", 1)[1])
        sub = payload.get("sub")
        if not sub:
            raise ValueError("missing subject")
        return uuid.UUID(sub)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def _get_current_user(request: Request, db: AsyncSession) -> User:
    user_id = _require_user_id(request)
    result = await db.execute(select(User).where(User.id == user_id, User.is_active == True))  # noqa: E712
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user


async def _require_admin(request: Request, db: AsyncSession) -> User:
    user = await _get_current_user(request, db)
    if not user.is_maintainer:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required")
    return user


def _safe_branch_part(value: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "-", value.strip()).strip(".-")
    return safe or "user"


async def _require_catalog_editor(request: Request, item: CatalogItem, db: AsyncSession) -> User:
    user = await _get_current_user(request, db)
    if user.is_maintainer:
        return user

    branch = (item.branch or "").strip()
    branch_prefix = settings.git_catalog_branch_prefix.strip("/").lower()
    branch_owner = branch.split("/", 1)[1].strip().lower() if branch.lower().startswith(f"{branch_prefix}/") and "/" in branch else None
    user_keys = {
        _safe_branch_part(user.username or "").lower(),
        _safe_branch_part((user.email or "").split("@", 1)[0]).lower(),
        (user.username or "").strip().lower(),
        (user.email or "").strip().lower(),
    }
    author_name = (item.author_name or "").strip().lower()
    author_email = (item.author_email or "").strip().lower()

    if (branch_owner and branch_owner in user_keys) or author_name in user_keys or author_email in user_keys:
        return user

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have permission to edit this catalog item")


async def _get_catalog_item(item_id: uuid.UUID, db: AsyncSession) -> CatalogItem:
    result = await db.execute(select(CatalogItem).where(CatalogItem.id == item_id, CatalogItem.is_active == True))  # noqa: E712
    item = result.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Catalog item not found")
    return item


async def _catalog_name_conflicts(kind: str, item_name: str, user: User, db: AsyncSession) -> dict:
    normalized = item_name.strip().lower()
    result = await db.execute(
        select(CatalogItem.author_name, CatalogItem.author_email)
        .where(
            CatalogItem.kind == kind,
            CatalogItem.is_active == True,  # noqa: E712
            func.lower(CatalogItem.name) == normalized,
        )
    )

    same_user_exists = False
    other_users = []
    seen = set()
    user_name = (user.username or "").strip().lower()
    user_email = (user.email or "").strip().lower()

    for author_name, author_email in result.all():
        a_name = (author_name or "").strip()
        a_email = (author_email or "").strip()
        name_match = bool(user_name and a_name.lower() == user_name)
        email_match = bool(user_email and a_email.lower() == user_email)

        if name_match or email_match:
            same_user_exists = True
            continue

        key = (a_name.lower(), a_email.lower())
        if key in seen:
            continue
        seen.add(key)
        other_users.append({"author_name": a_name or None, "author_email": a_email or None})

    return {
        "exists": bool(same_user_exists or other_users),
        "same_user_exists": same_user_exists,
        "other_users": other_users,
    }


@router.get("/projects")
async def list_catalog_projects(db: AsyncSession = Depends(get_db)):
    """List every project derived from `projects/<name>` branches in the catalog repo."""
    svc = GitCatalogService(db)
    projects = await svc.list_project_names()
    return {"items": projects, "total": len(projects)}


@router.get("/projects/{project_id}")
async def get_catalog_project(project_id: str, db: AsyncSession = Depends(get_db)):
    svc = GitCatalogService(db)
    try:
        return await svc.get_project_items(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")


@router.get("/{kind}", response_model=CatalogListResponse)
async def list_catalog_items(
    kind: str,
    search: Optional[str] = Query(None, max_length=200),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    if kind not in CATALOG_KINDS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown catalog kind")
    svc = GitCatalogService(db)
    return await svc.list_items(kind=kind, search=search, page=page, limit=limit)


@router.get("/{kind}/duplicate-check")
async def check_catalog_duplicate(
    kind: str,
    request: Request,
    item_name: str = Query(..., min_length=1, max_length=255),
    db: AsyncSession = Depends(get_db),
):
    if kind not in CATALOG_KINDS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown catalog kind")
    user = await _get_current_user(request, db)
    return await _catalog_name_conflicts(kind, item_name, user, db)


@router.get("/{kind}/task-projects")
async def list_catalog_task_projects(kind: str, db: AsyncSession = Depends(get_db)):
    """Distinct 'project' groupings currently assigned to items of this kind (e.g. for the
    Schedulers page's project filter dropdown). Named 'task-projects' to avoid confusion with
    the unrelated `projects/<name>` git-branch feature at GET /catalog/projects."""
    if kind not in CATALOG_KINDS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown catalog kind")
    svc = GitCatalogService(db)
    return {"projects": await svc.list_task_projects(kind)}


@router.get("/{kind}/task-tags")
async def list_catalog_task_tags(kind: str, db: AsyncSession = Depends(get_db)):
    """Distinct freeform category tags currently used across items of this kind (e.g. for the
    Edit form's Category suggestions)."""
    if kind not in CATALOG_KINDS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown catalog kind")
    svc = GitCatalogService(db)
    return {"tags": await svc.list_task_tags(kind)}



@router.post("/sync", status_code=status.HTTP_200_OK)
async def sync_catalog(db: AsyncSession = Depends(get_db)):
    """Manually trigger a full catalog sync (main + personal + project branches).

    Shares `GitCatalogService.sync_all()` with the automatic background loop
    (`_catalog_sync_loop` in main.py) so both trigger paths perform identical work.
    """
    svc = GitCatalogService(db)
    try:
        result = await svc.sync_all()
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    return result


@router.get("/detail/{item_id}")
async def get_catalog_detail(item_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    svc = GitCatalogService(db)
    try:
        return await svc.get_item_detail(item_id)
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Catalog item not found")


@router.get("/agent/{agent_id}")
async def get_catalog_for_agent(agent_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Resolve the git-backed catalog item that corresponds to an agent (for admin editing)."""
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent or not agent.source_git_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No catalog item for this agent")
    item_result = await db.execute(
        select(CatalogItem).where(
            CatalogItem.kind == "agents",
            CatalogItem.git_path == agent.source_git_path,
            CatalogItem.is_active == True,  # noqa: E712
        )
    )
    item = item_result.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No catalog item for this agent")
    svc = GitCatalogService(db)
    return await svc.get_item_detail(item.id)


@router.put("/{item_id}")
async def edit_catalog_item(
    item_id: uuid.UUID,
    request: Request,
    payload: dict,
    db: AsyncSession = Depends(get_db),
):
    """Edit a catalog card. Non-admin authors may normally only update maturity status
    (+ project/tags, see below) — EXCEPT for scheduler tasks, where the owner may also
    edit name/description/content themselves (no git-content moderation concerns there,
    unlike agents/skills/scripts)."""
    item = await _get_catalog_item(item_id, db)
    user = await _require_catalog_editor(request, item, db)
    svc = GitCatalogService(db)
    author_name = user.username or user.email.split("@", 1)[0]
    contributors = payload.get("contributors")
    if isinstance(contributors, str):
        contributors = [c.strip() for c in contributors.split(",")]
    can_edit_content = user.is_maintainer
    # Scheduler tasks have no git-content moderation concerns (unlike agents/skills/scripts'
    # actual code/docs), so their owner may rename/redescribe their own task directly.
    can_edit_name_description = can_edit_content or item.kind == "schedulers"
    try:
        return await svc.edit_item_on_main(
            item,
            name=payload.get("name") if can_edit_name_description else None,
            description=payload.get("description") if can_edit_name_description else None,
            content=payload.get("content") if can_edit_content else None,
            author_name=author_name,
            author_email=user.email,
            category=payload.get("category") if can_edit_content else None,
            contributors=contributors if can_edit_content else None,
            maturity_status=payload.get("maturity_status"),
            # Project + freeform category tags: any owner may organize their own item,
            # not just maintainers (unlike name/description/content/category/contributors above).
            project=payload.get("project"),
            tags=payload.get("tags"),
            is_maintainer=user.is_maintainer,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_catalog_item(
    item_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Delete a catalog item: removes its file/folder from git (commit + push
    on the item's own branch) and deactivates the DB row. Same ownership
    check as editing — only the uploader (their own personal/<username>
    branch) or a maintainer may do this.
    """
    item = await _get_catalog_item(item_id, db)
    user = await _require_catalog_editor(request, item, db)
    svc = GitCatalogService(db)
    author_name = user.username or user.email.split("@", 1)[0]
    try:
        await svc.delete_item(item, author_name=author_name, author_email=user.email, is_maintainer=user.is_maintainer)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@router.post("/{item_id}/generate-description")
async def generate_catalog_description(
    item_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    save: bool = False,
):
    """Admin-only: analyze the item's files with AI and produce a fresh description."""
    await _require_admin(request, db)
    item = await _get_catalog_item(item_id, db)
    svc = GitCatalogService(db)
    try:
        return await svc.generate_description(item, save=save)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))



@router.post("/{kind}/upload", response_model=CatalogUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_catalog_item(
    kind: str,
    request: Request,
    item_name: Optional[str] = Form(default=None),
    description: Optional[str] = Form(default=None),
    allow_existing_other_user: bool = Form(default=False),
    files: List[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db),
):
    if kind not in CATALOG_KINDS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown catalog kind")
    if kind == "scripts":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Script uploads are temporarily disabled while we roll out stronger content scanning. Please contact the AI community for help.",
        )
    user = await _get_current_user(request, db)
    if item_name and item_name.strip():
        conflict = await _catalog_name_conflicts(kind, item_name, user, db)
        if conflict["other_users"] and not allow_existing_other_user:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "DUPLICATE_NAME",
                    "message": f'{kind[:-1].capitalize() if kind.endswith("s") else kind.capitalize()} name "{item_name}" already exists for another user.',
                    **conflict,
                },
            )
    username = user.username or user.email.split("@", 1)[0]
    validator = FileValidationService()
    try:
        await validator.validate_files(files)
    except FileValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"code": exc.code, "message": exc.message})
    svc = GitCatalogService(db)
    try:
        return await svc.upload_files(
            kind=kind, username=username, email=user.email, files=files, item_name=item_name, description=description
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@router.post("/{item_id}/like", response_model=LikeResponse)
async def toggle_catalog_like(
    item_id: uuid.UUID,
    request: Request,
    body: LikeRequest,
    db: AsyncSession = Depends(get_db),
):
    user = await _get_current_user(request, db)
    item = await _get_catalog_item(item_id, db)

    result = await db.execute(
        select(CatalogItemLike).where(CatalogItemLike.user_id == user.id, CatalogItemLike.catalog_item_id == item.id)
    )
    existing = result.scalar_one_or_none()

    if body.action == "like" and existing is None:
        db.add(CatalogItemLike(id=uuid.uuid4(), user_id=user.id, catalog_item_id=item.id))
    elif body.action == "unlike" and existing is not None:
        await db.delete(existing)

    await db.flush()
    count_result = await db.execute(select(func.count(CatalogItemLike.id)).where(CatalogItemLike.catalog_item_id == item.id))
    item.like_count = count_result.scalar_one() or 0
    await db.commit()
    return LikeResponse(is_favorite=body.action == "like" and existing is None, like_count=item.like_count)


@router.get("/{item_id}/comments", response_model=List[CatalogCommentResponse])
async def list_catalog_comments(item_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    item = await _get_catalog_item(item_id, db)
    result = await db.execute(
        select(CatalogItemComment, User.username)
        .join(User, CatalogItemComment.user_id == User.id)
        .where(CatalogItemComment.catalog_item_id == item.id)
        .order_by(CatalogItemComment.created_at.asc())
    )
    return [
        CatalogCommentResponse(
            id=comment.id,
            catalog_item_id=comment.catalog_item_id,
            content=comment.content,
            created_at=comment.created_at,
            author_username=username,
        )
        for comment, username in result.all()
    ]


@router.post("/{item_id}/comments", response_model=CatalogCommentResponse, status_code=status.HTTP_201_CREATED)
async def create_catalog_comment(
    item_id: uuid.UUID,
    request: Request,
    payload: dict,
    db: AsyncSession = Depends(get_db),
):
    user = await _get_current_user(request, db)
    item = await _get_catalog_item(item_id, db)
    content = str(payload.get("content", "")).strip()
    if not content:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Comment content is required")

    comment = CatalogItemComment(id=uuid.uuid4(), catalog_item_id=item.id, user_id=user.id, content=content[:2000])
    db.add(comment)
    await db.flush()
    count_result = await db.execute(select(func.count(CatalogItemComment.id)).where(CatalogItemComment.catalog_item_id == item.id))
    item.comment_count = count_result.scalar_one() or 0
    await db.commit()
    return CatalogCommentResponse(
        id=comment.id,
        catalog_item_id=comment.catalog_item_id,
        content=comment.content,
        created_at=comment.created_at,
        author_username=user.username,
    )


@router.get("/{item_id}/install")
async def download_catalog_item(item_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    item = await _get_catalog_item(item_id, db)
    svc = GitCatalogService(db)
    try:
        path = svc.resolve_catalog_path(item.git_path)
    except (RuntimeError, FileNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    # Resolved version is still tracked server-side (see resolve_version) for
    # cache-busting/debugging, but the downloaded filename itself uses the
    # item's plain display name — a kind/slug/version-prefixed filename (e.g.
    # "schedulers-mount-faber-6m-build-v01.01.01.json") makes downstream tools
    # that surface the filename verbatim (like AAP's "looks like a scheduler
    # export" import prompt) show an unreadably long name.
    await svc.resolve_version(item)
    base_name = _safe_download_filename(item.name)

    if path.is_file():
        # Single-file items (hooks, schedulers, agents) download as their
        # own raw file instead of being wrapped in a zip. This matters for
        # e.g. a Scheduler export: the AAP VS Code extension detects a
        # scheduler-export JSON when it's opened in the editor and offers a
        # one-click "Import into AAP Scheduler" prompt — which only fires
        # if double-clicking the download opens the JSON directly, not a
        # zip that would first need to be extracted.
        data = path.read_bytes()
        filename = f"{base_name}{path.suffix}"
        media_type = "application/json" if path.suffix.lower() == ".json" else "application/octet-stream"
        return StreamingResponse(
            iter([data]),
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for child in path.rglob("*"):
            if child.is_file():
                archive.write(child, arcname=child.relative_to(path.parent).as_posix())
    zip_buffer.seek(0)
    filename = f"{base_name}.zip"
    return StreamingResponse(
        iter([zip_buffer.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _safe_download_filename(name: str) -> str:
    """Strip characters that are invalid/unsafe in a downloaded filename, keeping the plain title readable."""
    cleaned = re.sub(r'[\\/:*?"<>|]', "", name).strip()
    return cleaned or "download"