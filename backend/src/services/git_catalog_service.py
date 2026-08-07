"""Git-backed catalog sync and upload service."""
import asyncio
import base64
import json
import os
import re
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Iterable, List, Optional

import yaml
from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import Agent, AgentVersion, CatalogItem, User
from .llm_service import LLMService, fallback_catalog_analysis


CATALOG_KINDS = {"agents", "skills", "scripts", "mcp-servers", "hooks", "schedulers"}


@dataclass(frozen=True)
class CatalogDefinition:
    kind: str
    folder: str
    mode: str


CATALOG_DEFINITIONS = {
    "agents": CatalogDefinition("agents", "agents", "files"),
    "skills": CatalogDefinition("skills", "skills", "directories"),
    "scripts": CatalogDefinition("scripts", "scripts", "directories"),
    "mcp-servers": CatalogDefinition("mcp-servers", "mcp-servers", "directories"),
    "hooks": CatalogDefinition("hooks", "hooks", "files"),
    "schedulers": CatalogDefinition("schedulers", "schedulers", "files"),
}

READY_MATURITY_PATTERNS = (
    re.compile(r"\bjira\b", re.IGNORECASE),
    re.compile(r"\bconfluence\b", re.IGNORECASE),
    re.compile(r"\bgtest\b", re.IGNORECASE),
    re.compile(r"code\s*review", re.IGNORECASE),
)


class GitCatalogService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.repo_url = settings.git_catalog_repo_url
        self.repo_path = Path(settings.git_catalog_repo_path).resolve()
        self.main_branch = settings.git_catalog_main_branch
        self.catalog_root = settings.git_catalog_root.strip("/")
        self.branch_prefix = settings.git_catalog_branch_prefix.strip("/")
        self.project_branch_prefix = settings.git_catalog_project_branch_prefix.strip("/")
        self._auth_header_args = self._build_auth_header_args()

    def _build_auth_header_args(self) -> List[str]:
        """
        `-c http.extraHeader=...` args for network git commands (clone/fetch/
        pull/push), so a configured PAT (`GIT_CATALOG_USERNAME`/
        `GIT_CATALOG_TOKEN`) authenticates against the GHE remote instead of
        git falling back to an interactive credential prompt (which fails
        immediately since `GIT_TERMINAL_PROMPT=0`). Deliberately passed
        per-invocation via `-c` rather than `git config` or embedded in the
        remote URL, so the token is never written to `.git/config` or shown
        by `git remote -v`.
        """
        token = settings.git_catalog_token.strip()
        if not token:
            return []
        username = settings.git_catalog_username.strip() or "x-access-token"
        basic = base64.b64encode(f"{username}:{token}".encode("utf-8")).decode("ascii")
        return ["-c", f"http.extraHeader=Authorization: Basic {basic}"]

    async def sync_from_main(self) -> int:
        """Pull main and mirror catalog entries into the local database."""
        await asyncio.to_thread(self._ensure_main_checkout)

        seen_paths: set[str] = set()
        synced = 0
        for definition in CATALOG_DEFINITIONS.values():
            for entry_path in self._iter_catalog_paths(definition):
                repo_git_path = self._to_git_path(entry_path)
                seen_paths.add(self._storage_git_path(self.main_branch, repo_git_path))
                commit_info = await asyncio.to_thread(self._last_commit_info, repo_git_path)
                commit_info["authors"] = await asyncio.to_thread(self._all_authors, repo_git_path)
                await self._upsert_catalog_item(definition.kind, entry_path, repo_git_path, commit_info, self.main_branch, allow_analysis=True)
                if definition.kind == "agents":
                    await self._upsert_agent_from_git(entry_path, repo_git_path, commit_info, self.main_branch)
                synced += 1

        await self._deactivate_missing_items(seen_paths)
        await self.db.commit()
        return synced

    async def list_items(
        self,
        kind: str,
        search: Optional[str] = None,
        page: int = 1,
        limit: int = 50,
    ) -> dict:
        self._validate_kind(kind)
        limit = min(limit, 100)
        offset = (page - 1) * limit
        # Discover listing (skills/scripts/mcp-servers/hooks): show `main` +
        # `personal/<user>` branch items, but exclude `projects/<name>` branch
        # items - those belong only on the dedicated Project page
        # (get_project_items), not here.
        query = select(CatalogItem).where(
            CatalogItem.kind == kind,
            CatalogItem.is_active == True,  # noqa: E712
            ~CatalogItem.branch.like(f"{self.project_branch_prefix}/%"),
        )
        if search:
            term = f"%{search.lower()}%"
            query = query.where(
                or_(
                    func.lower(CatalogItem.name).like(term),
                    func.lower(CatalogItem.description).like(term),
                    func.lower(CatalogItem.tags).like(term),
                    func.lower(CatalogItem.git_path).like(term),
                    func.lower(CatalogItem.author_name).like(term),
                )
            )
        query = query.order_by(CatalogItem.name.asc(), CatalogItem.updated_at.desc())
        result = await self.db.execute(query)
        raw_items = list(result.scalars().all())

        # Hide personal-branch duplicates when the same name already exists in main.
        deduped_items: list[CatalogItem] = []
        by_name: dict[str, CatalogItem] = {}
        for item in raw_items:
            key = (item.name or "").strip().lower()
            if not key:
                deduped_items.append(item)
                continue
            existing = by_name.get(key)
            if existing is None:
                by_name[key] = item
                continue
            existing_main = (existing.branch or "").strip().lower() == self.main_branch.lower()
            current_main = (item.branch or "").strip().lower() == self.main_branch.lower()
            if current_main and not existing_main:
                by_name[key] = item
                continue
            if existing_main or current_main:
                continue
            # Neither duplicate is on main: prefer whichever copy has actually been
            # organized (a project assigned or category tags set) over an untouched
            # duplicate, so a user's own Project/Category edit on one row is never
            # silently shadowed by another stale row that happens to share the same name.
            existing_meta = self._catalog_metadata(existing)
            current_meta = self._catalog_metadata(item)
            existing_organized = bool(existing_meta.get("project")) or self._has_tags(existing.tags)
            current_organized = bool(current_meta.get("project")) or self._has_tags(item.tags)
            if current_organized and not existing_organized:
                by_name[key] = item

        deduped_items.extend(by_name.values())
        deduped_items.sort(key=lambda i: ((i.name or "").lower(), 0 if (i.branch or "").strip().lower() == self.main_branch.lower() else 1))

        total = len(deduped_items)
        items = deduped_items[offset:offset + limit]
        payload_items = []
        for item in items:
            try:
                tags = json.loads(item.tags) if item.tags else []
            except (json.JSONDecodeError, ValueError, TypeError):
                tags = []
            meta = self._catalog_metadata(item)
            payload_items.append({
                "id": item.id,
                "kind": item.kind,
                "name": item.name,
                "slug": item.slug,
                "description": item.description,
                "tags": tags if isinstance(tags, list) else [],
                "project": meta.get("project") or "",
                "git_path": self._repo_git_path(item.git_path),
                "branch": item.branch,
                "author_name": item.author_name,
                "author_email": item.author_email,
                "version": await self._resolve_item_version(item),
                "maturity_tier": self._catalog_maturity_tier(item.branch),
                "maturity_status": self._catalog_maturity_status(item, meta),
                "last_commit_sha": item.last_commit_sha,
                "last_commit_at": item.last_commit_at,
                "like_count": item.like_count or 0,
                "comment_count": item.comment_count or 0,
                "is_active": item.is_active,
                "created_at": item.created_at,
                "updated_at": item.updated_at,
            })
        return {"items": payload_items, "total": total, "page": page, "limit": limit}

    async def get_item_detail(self, item_id: uuid.UUID) -> dict:
        """Return a single catalog item with its file/README content for the detail view."""
        result = await self.db.execute(
            select(CatalogItem).where(CatalogItem.id == item_id, CatalogItem.is_active == True)  # noqa: E712
        )
        item = result.scalar_one_or_none()
        if item is None:
            raise FileNotFoundError(str(item_id))

        content = ""
        try:
            path = await asyncio.to_thread(self.resolve_catalog_path, item.git_path)
            content = await asyncio.to_thread(self._read_preview, path)
        except (RuntimeError, FileNotFoundError):
            content = ""

        try:
            tags = json.loads(item.tags) if item.tags else []
        except (json.JSONDecodeError, ValueError, TypeError):
            tags = []

        meta = self._catalog_metadata(item)
        contributors = meta.get("contributors") or []

        category = meta.get("category") if isinstance(meta, dict) else None
        if not category and item.kind == "agents":
            try:
                agent_result = await self.db.execute(
                    select(Agent).where(Agent.source_git_path == item.git_path)
                )
                linked_agent = agent_result.scalar_one_or_none()
                if linked_agent and linked_agent.category:
                    category = linked_agent.category
            except Exception:  # noqa: BLE001 - category is best-effort
                category = category

        version = self._extract_version_from_text(content)
        if not version:
            version = await self._resolve_item_version(item)

        return {
            "id": str(item.id),
            "kind": item.kind,
            "name": item.name,
            "slug": item.slug,
            "description": item.description or "",
            "category": category or "",
            "tags": tags if isinstance(tags, list) else [],
            "project": meta.get("project") or "",
            "git_path": self._repo_git_path(item.git_path),
            "branch": item.branch,
            "author_name": item.author_name,
            "author_email": item.author_email,
            "contributors": contributors if isinstance(contributors, list) else [],
            "version": version,
            "maturity_tier": self._catalog_maturity_tier(item.branch),
            "maturity_status": self._catalog_maturity_status(item, meta),
            "like_count": item.like_count or 0,
            "comment_count": item.comment_count or 0,
            "content": content,
            "last_commit_at": item.last_commit_at.isoformat() if item.last_commit_at else None,
        }

    async def upload_files(
        self,
        kind: str,
        username: str,
        email: Optional[str],
        files: List[UploadFile],
        item_name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> dict:
        self._validate_kind(kind)
        if kind == "scripts":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Script uploads are temporarily disabled while we roll out stronger content scanning. Please contact the AI community for help.",
            )
        if not files:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="At least one file is required")

        safe_username = self._safe_branch_part(username)
        branch_name = f"{self.branch_prefix}/{safe_username}"
        saved_paths = await asyncio.to_thread(
            self._write_uploads_to_branch,
            branch_name,
            kind,
            item_name,
            files,
            username,
            email,
        )
        await self._sync_uploaded_branch_items(kind, branch_name, saved_paths)
        if description and description.strip():
            await self._apply_uploaded_description(kind, branch_name, saved_paths, description.strip())
        return {"branch": branch_name, "paths": saved_paths}

    async def _apply_uploaded_description(
        self, kind: str, branch_name: str, saved_paths: List[str], description: str
    ) -> None:
        """Overrides the auto-derived description with the one the user typed in
        the publish form, for every catalog item just created/updated by this
        upload. Needed because uploads sync with `allow_analysis=False`, so
        without this the description would otherwise fall back to the file's
        first line (unreadable for e.g. a JSON scheduler export)."""
        entry_git_paths = self._catalog_entry_git_paths(kind, saved_paths)
        for repo_git_path in entry_git_paths:
            storage_git_path = self._storage_git_path(branch_name, repo_git_path)
            result = await self.db.execute(
                select(CatalogItem).where(CatalogItem.kind == kind, CatalogItem.git_path == storage_git_path)
            )
            item = result.scalar_one_or_none()
            if item:
                item.description = description
        await self.db.commit()

    async def edit_item_on_main(
        self,
        item: CatalogItem,
        name: Optional[str],
        description: Optional[str],
        content: Optional[str],
        author_name: str,
        author_email: Optional[str],
        category: Optional[str] = None,
        contributors: Optional[List[str]] = None,
        maturity_status: Optional[str] = None,
        project: Optional[str] = None,
        tags: Optional[List[str]] = None,
        is_maintainer: bool = False,
    ) -> dict:
        """Update item metadata and optionally commit content to the item's branch."""
        if name and name.strip():
            item.name = name.strip()
            item.slug = self._slug(item.name)
        if description is not None:
            item.description = description.strip() or None

        # Persist category, contributors, maturity status, and project inside metadata_json.
        clean_contributors = None
        if contributors is not None:
            clean_contributors = [c.strip() for c in contributors if c and c.strip()]
        if (
            category is not None
            or clean_contributors is not None
            or maturity_status is not None
            or project is not None
            or (item.kind == "schedulers" and (name is not None or description is not None))
        ):
            meta = self._catalog_metadata(item)
            if category is not None:
                meta["category"] = category.strip() or None
            if clean_contributors is not None:
                meta["contributors"] = [{"name": n} for n in clean_contributors]
            if maturity_status is not None:
                meta["maturity_status"] = self._normalize_maturity_status(maturity_status)
            if project is not None:
                meta["project"] = project.strip() or None
            # Scheduler tasks: once the owner manually renames/redescribes their task,
            # remember that so the next catalog sync doesn't silently revert it back to
            # the exported JSON's own name/description (see _upsert_catalog_item).
            if item.kind == "schedulers" and name is not None:
                meta["name_overridden"] = True
            if item.kind == "schedulers" and description is not None:
                meta["description_source"] = "manual"
            item.metadata_json = json.dumps(meta)

        # Freeform "category" tags (independent of the single admin-controlled `category`
        # field above) — any owner may set these on their own item.
        if tags is not None:
            clean_tags = [t.strip() for t in tags if t and t.strip()]
            item.tags = json.dumps(clean_tags)

        if content is not None:
            await asyncio.to_thread(
                self._write_item_content_to_branch,
                item.kind,
                item.git_path,
                content,
                author_name,
                author_email,
                item.branch or self.main_branch,
                is_maintainer,
            )

        # Keep the linked agent row in sync for agent cards.
        if item.kind == "agents":
            result = await self.db.execute(select(Agent).where(Agent.source_git_path == item.git_path))
            agent = result.scalar_one_or_none()
            if agent:
                if name and name.strip():
                    agent.name = name.strip()
                if description is not None:
                    agent.description = description.strip() or agent.description
                if content is not None:
                    agent.manual = content
                if category is not None:
                    agent.category = category.strip() or None
                if clean_contributors is not None:
                    agent.contributors = json.dumps(clean_contributors) if clean_contributors else None
                agent.source_branch = item.branch or self.main_branch
                if maturity_status is not None:
                    agent.maturity_status = self._normalize_maturity_status(maturity_status)

        await self.db.commit()
        return await self.get_item_detail(item.id)

    async def generate_description(
        self,
        item: CatalogItem,
        save: bool = False,
    ) -> dict:
        """Analyze the item's files with the LLM and produce a fresh description + tags."""
        try:
            path = await asyncio.to_thread(self.resolve_catalog_path, item.git_path)
        except (RuntimeError, FileNotFoundError) as exc:
            raise RuntimeError(f"Could not read item files: {exc}") from exc

        content = await asyncio.to_thread(self._read_item_full_text, path)
        result = await LLMService().analyze_catalog_item(item.kind, item.name, self._repo_git_path(item.git_path), content)
        description = (result.get("description") or "").strip()
        tags = result.get("tags") or []

        if save and description:
            item.description = description
            if isinstance(tags, list) and tags:
                item.tags = json.dumps(tags)
            if item.kind == "agents":
                agent_result = await self.db.execute(
                    select(Agent).where(Agent.source_git_path == item.git_path)
                )
                agent = agent_result.scalar_one_or_none()
                if agent:
                    agent.description = description
            await self.db.commit()

        return {"description": description, "tags": tags if isinstance(tags, list) else [], "saved": bool(save and description)}

    def _write_item_content_to_branch(
        self,
        kind: str,
        git_path: str,
        content: str,
        author_name: str,
        author_email: Optional[str],
        branch_name: str,
        is_maintainer: bool = False,
    ) -> None:
        self._ensure_main_checkout()
        if branch_name == self.main_branch:
            if not is_maintainer:
                raise RuntimeError("Only maintainers may commit directly to the main branch")
            self._run_git(["checkout", self.main_branch], cwd=self.repo_path)
        else:
            if not is_maintainer and not branch_name.startswith(f"{self.branch_prefix}/"):
                raise RuntimeError("Non-maintainers may only publish to their own feature branch")
            self._checkout_upload_branch(branch_name)
        self._run_git(["config", "user.name", author_name], cwd=self.repo_path)
        self._run_git(["config", "user.email", author_email or f"{author_name}@agents.local"], cwd=self.repo_path)

        target = (self.repo_path / git_path).resolve()
        if not str(target).startswith(str(self.repo_path)):
            raise RuntimeError("Refusing to write outside the catalog repository")

        # Directory-mode catalog items store their preview/content in README.md.
        if target.is_dir():
            target = target / "README.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

        rel = self._to_git_path(target)
        self._run_git(["add", rel], cwd=self.repo_path)
        status_output = self._run_git(["status", "--porcelain", "--", rel], cwd=self.repo_path, capture=True)
        if status_output.strip():
            self._run_git(["commit", "-m", f"Update {kind} catalog item: {rel}"], cwd=self.repo_path)
            self._run_git(["push", "origin", branch_name], cwd=self.repo_path, network=True)

    async def delete_item(
        self,
        item: CatalogItem,
        author_name: str,
        author_email: Optional[str],
        is_maintainer: bool = False,
    ) -> None:
        """
        Removes a catalog item's file/folder from git (commit + push on the
        item's own branch) and soft-deletes the DB row. Removing the git
        entry — not just flipping `is_active` — matters because periodic
        personal-branch resync (`sync_all_personal_branches`) re-upserts
        every file it still finds on that branch and always sets
        `is_active = True`; without deleting the file, a soft-delete alone
        would get silently resurrected on the next sync pass.
        """
        branch_name = item.branch or self.main_branch
        repo_git_path = self._repo_git_path(item.git_path)
        await asyncio.to_thread(
            self._delete_item_from_branch, item.kind, repo_git_path, branch_name, author_name, author_email, is_maintainer
        )
        item.is_active = False
        if item.kind == "agents":
            result = await self.db.execute(select(Agent).where(Agent.source_git_path == item.git_path))
            agent = result.scalar_one_or_none()
            if agent:
                agent.is_active = False
        await self.db.commit()

    def _delete_item_from_branch(
        self,
        kind: str,
        repo_git_path: str,
        branch_name: str,
        author_name: str,
        author_email: Optional[str],
        is_maintainer: bool,
    ) -> None:
        self._ensure_main_checkout()
        if branch_name == self.main_branch:
            if not is_maintainer:
                raise RuntimeError("Only maintainers may delete items from the main branch")
            self._run_git(["checkout", self.main_branch], cwd=self.repo_path)
        else:
            if not is_maintainer and not branch_name.startswith(f"{self.branch_prefix}/"):
                raise RuntimeError("Non-maintainers may only delete items from their own feature branch")
            self._checkout_upload_branch(branch_name)
        self._run_git(["config", "user.name", author_name], cwd=self.repo_path)
        self._run_git(["config", "user.email", author_email or f"{author_name}@agents.local"], cwd=self.repo_path)

        target = (self.repo_path / repo_git_path).resolve()
        if not str(target).startswith(str(self.repo_path)):
            raise RuntimeError("Refusing to delete outside the catalog repository")
        if not target.exists():
            return

        self._run_git(["rm", "-r", "-q", "--", repo_git_path], cwd=self.repo_path)
        status_output = self._run_git(["status", "--porcelain", "--", repo_git_path], cwd=self.repo_path, capture=True)
        if status_output.strip():
            self._run_git(["commit", "-m", f"Remove {kind} catalog item: {repo_git_path}"], cwd=self.repo_path)
            self._run_git(["push", "origin", branch_name], cwd=self.repo_path, network=True)

    def resolve_catalog_path(self, git_path: str) -> Path:
        """Return the local filesystem path for a catalog git path."""
        if not (self.repo_path / ".git").exists():
            self._ensure_main_checkout()
        branch_name, repo_git_path = self._split_storage_git_path(git_path)
        self._checkout_catalog_branch(branch_name)
        path = (self.repo_path / repo_git_path).resolve()
        if not str(path).startswith(str(self.repo_path)) or not path.exists():
            raise FileNotFoundError(git_path)
        return path

    def _ensure_main_checkout(self) -> None:
        self.repo_path.parent.mkdir(parents=True, exist_ok=True)
        already_cloned = (self.repo_path / ".git").exists()
        if not already_cloned:
            if self.repo_path.exists() and any(self.repo_path.iterdir()):
                raise RuntimeError(f"Git catalog path is not an empty git repository: {self.repo_path}")
            self._run_git(["clone", self.repo_url, str(self.repo_path)], cwd=self.repo_path.parent, network=True)

        try:
            # --prune removes stale remote-tracking refs (e.g. origin/personal/x)
            # for branches that were deleted on the remote, so branch-existence
            # checks below don't act on out-of-date information.
            self._run_git(["fetch", "origin", "--prune"], cwd=self.repo_path, network=True)
            self._run_git(["checkout", self.main_branch], cwd=self.repo_path)
            self._run_git(["pull", "--ff-only", "origin", self.main_branch], cwd=self.repo_path, network=True)
        except RuntimeError:
            # Network/remote unavailable — fall back to the existing local checkout if present.
            if not already_cloned:
                raise
            self._run_git(["checkout", self.main_branch], cwd=self.repo_path)

    def _iter_catalog_paths(self, definition: CatalogDefinition) -> Iterable[Path]:
        root = self.repo_path / self.catalog_root / definition.folder
        if not root.exists():
            return []
        if definition.mode == "files":
            return sorted(
                p for p in root.iterdir()
                if p.is_file() and not p.name.startswith(".")
            )
        directories = sorted(
            p for p in root.iterdir()
            if p.is_dir() and not p.name.startswith(".")
        )
        if directories:
            return directories
        return sorted(p for p in root.iterdir() if p.is_file() and not p.name.startswith("."))

    async def _upsert_catalog_item(
        self,
        kind: str,
        entry_path: Path,
        repo_git_path: str,
        commit_info: dict,
        branch_name: str,
        allow_analysis: bool,
    ) -> None:
        storage_git_path = self._storage_git_path(branch_name, repo_git_path)
        result = await self.db.execute(select(CatalogItem).where(CatalogItem.kind == kind, CatalogItem.git_path == storage_git_path))
        item = result.scalar_one_or_none()
        if item is None:
            item = CatalogItem(id=uuid.uuid4(), kind=kind, git_path=storage_git_path, slug=self._slug(entry_path.stem))
            self.db.add(item)

        # Scheduler tasks only: once the owner has manually renamed their task (see
        # edit_item_on_main), never let a sync silently revert the name back to the
        # filename/exported-JSON name.
        name_overridden = kind == "schedulers" and bool(self._catalog_metadata(item).get("name_overridden"))
        if not name_overridden:
            item.name = self._display_name(entry_path)
            item.slug = self._slug(item.name)
        item.branch = branch_name
        item.last_commit_sha = commit_info.get("sha")
        item.last_commit_at = commit_info.get("committed_at")
        # Dedupe case-insensitively - the same person can show up twice here if
        # their display name was typed with different casing across commits.
        contributors = self._dedupe_contributor_entries(commit_info.get("authors") or [])
        preview = self._read_preview(entry_path)
        # Scheduler tasks are exported as JSON (see AAP's `exportSchedules`) with their own
        # name/description — prefer those over the filename/raw-JSON-first-line fallbacks below.
        scheduler_title, scheduler_description = (
            self._scheduler_export_summary(preview) if kind == "schedulers" else (None, None)
        )
        if scheduler_title and not name_overridden:
            item.name = scheduler_title
            item.slug = self._slug(item.name)
        # Prefer the author declared in the file's own frontmatter metadata over
        # the git commit author, since the committer may just be whoever synced
        # the branch rather than the actual owner of the agent/skill/script.
        item.author_name = self._frontmatter_author(preview) or commit_info.get("author_name")
        item.author_email = commit_info.get("author_email")
        version = self._extract_version_from_text(preview) or "v01.01.01"
        meta = self._catalog_metadata(item)
        meta.update({
            "source": "git",
            "mode": "directory" if entry_path.is_dir() else "file",
            "repo_git_path": repo_git_path,
            "contributors": contributors,
            "version": version,
            "maturity_status": self._catalog_maturity_status(item, meta),
        })
        # Record the item's own frontmatter `name:` (its display name, e.g.
        # "JIRA Ticket Analyzer") distinct from the filename-derived `item.name`
        # (e.g. "jira"), so usage AAP reports under the display name can be matched
        # back to this catalog entry (see the agent-usage summary).
        frontmatter_name = self._frontmatter_name(preview)
        if frontmatter_name:
            meta["display_name"] = frontmatter_name
        else:
            meta.pop("display_name", None)
        # A description is only considered "final" once the LLM has actually produced
        # it (or we've accepted the author's own frontmatter description as good
        # enough). Re-running the LLM analysis on every sync would be wasteful once
        # an item already has a good result, so we cache the git commit sha that was
        # analyzed (`meta["analyzed_commit_sha"]`) - this is the same per-path commit
        # sha already computed for `item.last_commit_sha` (via `_last_commit_info`),
        # so it precisely reflects "has this file's content changed since we last
        # summarized it" without needing a separate timestamp. Only a "fallback"
        # (low-quality heuristic) result keeps being retried unconditionally on every
        # sync, since it means analysis never actually succeeded for this item.
        # Fallback priority when the LLM is unavailable/fails: the author's own
        # declared `description:` frontmatter field (reliable, human-written) beats
        # the crude "first non-empty line" heuristic, which often just echoes a
        # frontmatter `name:` line or other noise.
        frontmatter_description = scheduler_description or self._frontmatter_description(preview)
        current_sha = commit_info.get("sha")
        content_changed = bool(current_sha) and current_sha != meta.get("analyzed_commit_sha")
        description_source = meta.get("description_source")
        needs_analysis = allow_analysis and description_source != "manual" and (
            not item.description
            or not self._has_tags(item.tags)
            # Legacy rows synced before description_source tracking existed have no
            # key at all here (None) - without this they'd be stuck with old garbage
            # (e.g. a raw frontmatter "name:" line) forever, since None != "fallback".
            or description_source in (None, "fallback")
            or (description_source in ("llm", "frontmatter") and content_changed)
        )
        if needs_analysis:
            analysis = await self._analyze_catalog_item(kind, item.name, repo_git_path, entry_path)
            analyzed_description = (analysis.get("description") or "").strip()
            if analyzed_description and analysis.get("source") == "llm":
                item.description = analyzed_description
                meta["description_source"] = "llm"
                meta["analyzed_commit_sha"] = current_sha
            elif frontmatter_description:
                item.description = frontmatter_description
                meta["description_source"] = "frontmatter"
                meta["analyzed_commit_sha"] = current_sha
            elif analyzed_description:
                item.description = analyzed_description
                meta["description_source"] = "fallback"
                meta.pop("analyzed_commit_sha", None)
            elif not item.description:
                item.description = self._first_meaningful_line(preview) or f"Git-backed {kind[:-1] if kind.endswith('s') else kind} from {repo_git_path}"
                meta["description_source"] = "fallback"
                meta.pop("analyzed_commit_sha", None)
            if not self._has_tags(item.tags):
                tags = analysis.get("tags") or []
                item.tags = json.dumps(tags) if tags else item.tags
        elif not item.description:
            item.description = frontmatter_description or self._first_meaningful_line(preview) or f"Git-backed {kind[:-1] if kind.endswith('s') else kind} from {repo_git_path}"
            meta["description_source"] = "frontmatter" if frontmatter_description else "fallback"
        item.metadata_json = json.dumps(meta)
        item.is_active = True

    async def _upsert_agent_from_git(self, entry_path: Path, repo_git_path: str, commit_info: dict, branch_name: str) -> None:
        storage_git_path = self._storage_git_path(branch_name, repo_git_path)
        author = await self._ensure_git_author_user(commit_info)
        result = await self.db.execute(select(Agent).where(Agent.source_git_path == storage_git_path))
        agent = result.scalar_one_or_none()
        content = self._read_preview(entry_path)
        name = self._display_name(entry_path)
        description = self._frontmatter_description(content) or self._first_meaningful_line(content) or f"Git-backed agent from {repo_git_path}"
        # Prefer the AI-generated catalog summary (already computed for this git_path in
        # the same sync pass) so agent cards match the catalog "agents" tab and never
        # show a name-only / empty description.
        catalog_result = await self.db.execute(
            select(CatalogItem).where(CatalogItem.kind == "agents", CatalogItem.git_path == storage_git_path)
        )
        catalog_item = catalog_result.scalar_one_or_none()
        if catalog_item and catalog_item.description:
            description = catalog_item.description
        attached_files = [{"name": entry_path.name, "type": "agent", "path": repo_git_path}]

        if agent is None:
            agent = Agent(
                id=uuid.uuid4(),
                name=name,
                slug=await self._unique_agent_slug(self._slug(name)),
                author_id=author.id,
                category="git",
                repository_url=self.repo_url,
                license="MIT",
                source_kind="agents",
                source_git_path=storage_git_path,
                is_active=True,
            )
            self.db.add(agent)
            await self.db.flush()
            self.db.add(AgentVersion(
                id=uuid.uuid4(),
                agent_id=agent.id,
                version_number="1.0.0",
                agent_file_path=repo_git_path,
                description=description,
                manual=content,
                is_active=True,
            ))

        agent.name = name
        agent.description = description
        agent.manual = content
        agent.author_id = author.id
        agent.repository_url = self.repo_url
        contributor_names = [a.get("name") for a in (commit_info.get("authors") or []) if a.get("name")]
        if not contributor_names and commit_info.get("author_name"):
            contributor_names = [commit_info.get("author_name")]
        frontmatter_author = self._frontmatter_author(content)
        if frontmatter_author:
            # Surface the metadata-declared author as the primary contributor
            # so agent cards display the actual owner, not just the last committer.
            contributor_names = [frontmatter_author] + contributor_names
        # Dedupe case-insensitively (keeping the first-seen casing) so the same
        # person doesn't show up twice just because their name was typed with
        # different capitalization in the frontmatter vs. git commit history.
        contributor_names = self._dedupe_names_preserve_order(contributor_names)
        agent.contributors = json.dumps(contributor_names) if contributor_names else None
        agent.attached_files = json.dumps(attached_files)
        agent.source_kind = "agents"
        agent.source_git_path = storage_git_path
        agent.source_branch = branch_name
        agent.maturity_status = self._catalog_maturity_status(catalog_item, self._catalog_metadata(catalog_item)) if catalog_item else self._default_maturity_status(branch_name, name)
        agent.is_active = True

    async def _ensure_git_author_user(self, commit_info: dict) -> User:
        email = commit_info.get("author_email") or "git-catalog@agents.local"
        result = await self.db.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        if user:
            if commit_info.get("author_name") and not user.username:
                user.username = commit_info["author_name"]
            return user

        user = User(
            id=uuid.uuid4(),
            email=email,
            password_hash="git-catalog-user",
            username=commit_info.get("author_name") or email.split("@", 1)[0],
            is_active=True,
        )
        self.db.add(user)
        await self.db.flush()
        return user

    async def _deactivate_missing_items(self, seen_paths: set[str]) -> None:
        result = await self.db.execute(select(CatalogItem).where(CatalogItem.branch == self.main_branch))
        for item in result.scalars().all():
            if item.git_path not in seen_paths:
                item.is_active = False

        agent_result = await self.db.execute(
            select(Agent).where(
                Agent.source_kind == "agents",
                or_(Agent.source_branch.is_(None), Agent.source_branch == "", Agent.source_branch == self.main_branch),
            )
        )
        for agent in agent_result.scalars().all():
            if agent.source_git_path not in seen_paths:
                agent.is_active = False

    async def _deactivate_branches_removed_from_remote(self, prefix: str, live_branches: set[str]) -> None:
        """Deactivate catalog items/agents left over from a `<prefix>/*` branch that
        no longer exists on origin.

        `sync_all_personal_branches()`/`sync_all_project_branches()` only ever loop
        over branches `_list_local_branches_with_prefix()` currently reports (origin
        is the source of truth, and it already prunes stale local branch heads) - a
        branch that was deleted upstream is simply never visited again, so without
        this step its previously-synced rows would stay `is_active=True` forever
        and keep showing in the UI even though the source branch is gone.
        """
        result = await self.db.execute(select(CatalogItem).where(CatalogItem.branch.like(f"{prefix}/%")))
        for item in result.scalars().all():
            if item.is_active and item.branch not in live_branches:
                item.is_active = False

        agent_result = await self.db.execute(select(Agent).where(Agent.source_branch.like(f"{prefix}/%")))
        for agent in agent_result.scalars().all():
            if agent.is_active and agent.source_branch not in live_branches:
                agent.is_active = False
        await self.db.commit()

    async def _sync_uploaded_branch_items(self, kind: str, branch_name: str, saved_paths: List[str]) -> None:
        entry_git_paths = self._catalog_entry_git_paths(kind, saved_paths)
        await self._sync_branch_items(branch_name, {kind}, entry_git_paths)

    async def sync_all_personal_branches(self) -> int:
        """Sync every local personal branch for every catalog kind.

        Runs on the same interval-based background schedule as sync_from_main
        (see _catalog_sync_loop in main.py), rather than being throttled
        per-request. Uploads via the web UI already sync immediately
        (see _sync_uploaded_branch_items), so this periodic resync only needs
        to catch changes made outside that flow (e.g. a branch updated
        elsewhere).
        """
        try:
            branches = await asyncio.to_thread(self._list_local_personal_branches)
        except RuntimeError:
            return 0
        all_kinds = set(CATALOG_DEFINITIONS.keys())
        for branch_name in branches:
            await self._sync_branch_items(branch_name, all_kinds)
        await self._deactivate_branches_removed_from_remote(self.branch_prefix, set(branches))
        return len(branches)

    async def sync_all_project_branches(self) -> int:
        """Sync every `projects/<name>` branch for every catalog kind.

        Mirrors `sync_all_personal_branches` but for project branches, which
        hold project-specific agents/skills/scripts curated by a team rather
        than a single user's personal uploads.
        """
        try:
            branches = await asyncio.to_thread(self._list_local_project_branches)
        except RuntimeError:
            return 0
        all_kinds = set(CATALOG_DEFINITIONS.keys())
        for branch_name in branches:
            await self._sync_branch_items(branch_name, all_kinds)
        await self._deactivate_branches_removed_from_remote(self.project_branch_prefix, set(branches))
        return len(branches)

    async def sync_all(self) -> dict:
        """Full catalog sync: main branch + every personal branch + every project
        branch. Used by both the manual `POST /api/catalog/sync` endpoint and the
        automatic background loop (`_catalog_sync_loop` in main.py) so the two
        trigger paths always perform the exact same work instead of the manual
        endpoint doing a partial (main-only) sync.
        """
        synced_main = await self.sync_from_main()
        synced_personal = await self.sync_all_personal_branches()
        synced_projects = await self.sync_all_project_branches()
        return {
            "synced": synced_main,
            "synced_personal_branches": synced_personal,
            "synced_project_branches": synced_projects,
        }

    async def list_project_names(self) -> List[dict]:
        """Return every known project derived from `projects/<name>` branches."""
        try:
            branches = await asyncio.to_thread(self._list_local_project_branches)
        except RuntimeError:
            branches = []
        projects = []
        for branch_name in branches:
            project_id = branch_name.split("/", 1)[1] if "/" in branch_name else branch_name
            projects.append({
                "id": project_id,
                "name": self._project_display_name(project_id),
                "branch": branch_name,
            })
        return projects

    async def get_project_items(self, project_id: str) -> dict:
        """Return project-specific catalog items plus reused main-branch agents.

        Top section: items committed under the project's own
        `projects/<project_id>` branch (agents, skills, scripts, mcp-servers,
        hooks) that are NOT already identical copies of a `main`-branch item
        (those are considered "reused" and are omitted here to avoid showing
        them twice). Bottom section: agents already available on `main` that
        the project can reuse without any project-specific fork.
        """
        branch_name = f"{self.project_branch_prefix}/{project_id}"
        result = await self.db.execute(
            select(CatalogItem).where(CatalogItem.branch == branch_name, CatalogItem.is_active == True)  # noqa: E712
        )
        project_rows = list(result.scalars().all())
        if not project_rows:
            raise FileNotFoundError(project_id)

        main_all_result = await self.db.execute(
            select(CatalogItem.kind, CatalogItem.git_path).where(
                CatalogItem.branch == self.main_branch,
                CatalogItem.is_active == True,  # noqa: E712
            )
        )
        # `git_path` is stored as a plain repo path on `main` but as
        # "<branch>::<repo path>" on non-main branches, so normalize both
        # sides via `_repo_git_path()` before comparing.
        main_paths = {(kind, self._repo_git_path(git_path)) for kind, git_path in main_all_result.all()}

        sections: dict[str, list] = {kind: [] for kind in CATALOG_DEFINITIONS}
        for item in sorted(project_rows, key=lambda i: (i.kind, (i.name or "").lower())):
            if (item.kind, self._repo_git_path(item.git_path)) in main_paths:
                continue  # reused unchanged from main - shown in main_agents / not duplicated here
            sections.setdefault(item.kind, []).append(await self._catalog_item_payload(item))

        main_result = await self.db.execute(
            select(CatalogItem).where(
                CatalogItem.kind == "agents",
                CatalogItem.branch == self.main_branch,
                CatalogItem.is_active == True,  # noqa: E712
            ).order_by(CatalogItem.name.asc())
        )
        main_agents = [await self._catalog_item_payload(item) for item in main_result.scalars().all()]

        return {
            "id": project_id,
            "name": self._project_display_name(project_id),
            "branch": branch_name,
            "sections": sections,
            "main_agents": main_agents,
        }

    async def _catalog_item_payload(self, item: CatalogItem) -> dict:
        try:
            tags = json.loads(item.tags) if item.tags else []
        except (json.JSONDecodeError, ValueError, TypeError):
            tags = []
        meta = self._catalog_metadata(item)
        return {
            "id": item.id,
            "kind": item.kind,
            "name": item.name,
            "slug": item.slug,
            "description": item.description,
            "tags": tags if isinstance(tags, list) else [],
            "git_path": self._repo_git_path(item.git_path),
            "branch": item.branch,
            "author_name": item.author_name,
            "author_email": item.author_email,
            "version": await self._resolve_item_version(item),
            "maturity_tier": self._catalog_maturity_tier(item.branch),
            "maturity_status": self._catalog_maturity_status(item, meta),
            "last_commit_sha": item.last_commit_sha,
            "last_commit_at": item.last_commit_at,
            "like_count": item.like_count or 0,
            "comment_count": item.comment_count or 0,
            "is_active": item.is_active,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
        }

    def _project_display_name(self, project_id: str) -> str:
        cleaned = re.sub(r"[-_]+", " ", str(project_id or "").strip())
        return cleaned.title() if cleaned else project_id

    async def _sync_branch_items(
        self,
        branch_name: str,
        kinds: set[str],
        allowed_repo_git_paths: Optional[set[str]] = None,
    ) -> None:
        seen_paths: set[str] = set()
        try:
            await asyncio.to_thread(self._checkout_catalog_branch, branch_name)
            for kind in kinds:
                definition = CATALOG_DEFINITIONS[kind]
                entry_paths = await asyncio.to_thread(lambda d=definition: list(self._iter_catalog_paths(d)))
                for entry_path in entry_paths:
                    repo_git_path = self._to_git_path(entry_path)
                    if allowed_repo_git_paths is not None and repo_git_path not in allowed_repo_git_paths:
                        continue
                    seen_paths.add(self._storage_git_path(branch_name, repo_git_path))
                    commit_info = await asyncio.to_thread(self._last_commit_info, repo_git_path)
                    commit_info["authors"] = await asyncio.to_thread(self._all_authors, repo_git_path)
                    # Allow LLM analysis here too so items that only ever exist on a
                    # personal/project branch (not yet merged to main) still get a
                    # generated description/tags instead of being stuck with the
                    # generic placeholder text forever.
                    await self._upsert_catalog_item(kind, entry_path, repo_git_path, commit_info, branch_name, allow_analysis=True)
                    if kind == "agents":
                        await self._upsert_agent_from_git(entry_path, repo_git_path, commit_info, branch_name)
            # Only deactivate items removed from the branch when this was a full,
            # unrestricted scan of every kind (allowed_repo_git_paths is None).
            # `_sync_uploaded_branch_items` passes a restricted set covering only
            # the just-uploaded files for a single kind - running deactivation
            # there would incorrectly hide every other pre-existing item on the
            # branch that simply wasn't part of this particular upload.
            if allowed_repo_git_paths is None and kinds == set(CATALOG_DEFINITIONS.keys()):
                await self._deactivate_missing_branch_items(branch_name, seen_paths)
            await self.db.commit()
        finally:
            if (self.repo_path / ".git").exists():
                await asyncio.to_thread(self._checkout_catalog_branch, self.main_branch)

    async def _deactivate_missing_branch_items(self, branch_name: str, seen_paths: set[str]) -> None:
        """Soft-delete catalog items/agents still marked active for `branch_name`
        whose git file is no longer present on that branch (e.g. deleted directly
        via git rather than through the app's own delete_item()/UI flow).

        Mirrors `_deactivate_missing_items` (which does this for `main`) but is
        scoped to a single personal/project branch so it can run per-branch
        inside `_sync_branch_items` without touching other branches' rows.
        """
        result = await self.db.execute(select(CatalogItem).where(CatalogItem.branch == branch_name))
        for item in result.scalars().all():
            if item.is_active and item.git_path not in seen_paths:
                item.is_active = False

        agent_result = await self.db.execute(select(Agent).where(Agent.source_branch == branch_name))
        for agent in agent_result.scalars().all():
            if agent.is_active and agent.source_git_path not in seen_paths:
                agent.is_active = False

    def _write_uploads_to_branch(
        self,
        branch_name: str,
        kind: str,
        item_name: Optional[str],
        files: List[UploadFile],
        author_name: str,
        author_email: Optional[str],
    ) -> List[str]:
        self._ensure_main_checkout()
        self._checkout_upload_branch(branch_name)
        self._run_git(["config", "user.name", author_name], cwd=self.repo_path)
        self._run_git(["config", "user.email", author_email or f"{author_name}@agents.local"], cwd=self.repo_path)

        definition = CATALOG_DEFINITIONS[kind]
        base_dir = self.repo_path / self.catalog_root / definition.folder
        target_dir = base_dir
        if definition.mode == "directories":
            folder_name = self._safe_path_part(item_name or Path(files[0].filename or "item").stem)
            target_dir = base_dir / folder_name
        target_dir = target_dir.resolve()
        if not str(target_dir).startswith(str(self.repo_path)):
            raise RuntimeError("Refusing to write outside the catalog repository")
        target_dir.mkdir(parents=True, exist_ok=True)

        saved_paths = []
        for upload in files:
            filename = self._safe_filename(upload.filename or "upload.txt")
            target = (target_dir / filename).resolve()
            if not str(target).startswith(str(self.repo_path)):
                raise RuntimeError("Refusing to write outside the catalog repository")
            upload.file.seek(0)
            with target.open("wb") as fh:
                shutil.copyfileobj(upload.file, fh)
            saved_paths.append(self._to_git_path(target))

        self._run_git(["add", *saved_paths], cwd=self.repo_path)
        status_output = self._run_git(["status", "--porcelain", "--", *saved_paths], cwd=self.repo_path, capture=True)
        if status_output.strip():
            raw_name = item_name or Path(files[0].filename or "item").stem
            display_name = " ".join(raw_name.split())[:120]
            self._run_git(["commit", "-m", f"Add {kind} catalog item: {display_name}"], cwd=self.repo_path)
            self._run_git(["push", "-u", "origin", branch_name], cwd=self.repo_path, network=True)

        return saved_paths

    def _checkout_upload_branch(self, branch_name: str) -> None:
        # Origin is the source of truth. If the branch still exists there,
        # always reset the local branch to match it (discarding any stale
        # local-only commits from a prior run against an old/deleted branch).
        remote_branch = f"origin/{branch_name}"
        if self._git_ref_exists(remote_branch):
            self._run_git(["checkout", "-B", branch_name, remote_branch], cwd=self.repo_path)
            return
        # The branch no longer exists on origin (never existed, or was deleted
        # e.g. via SourceTree). Drop any stale local branch ref left over from
        # before the deletion so old committed files don't resurface, then
        # start a fresh branch from the current main.
        if self._git_ref_exists(branch_name):
            self._run_git(["branch", "-D", branch_name], cwd=self.repo_path)
        self._run_git(["checkout", "-B", branch_name, f"origin/{self.main_branch}"], cwd=self.repo_path)

    def _checkout_catalog_branch(self, branch_name: Optional[str]) -> None:
        normalized_branch = str(branch_name or self.main_branch).strip() or self.main_branch
        if normalized_branch == self.main_branch:
            self._run_git(["checkout", self.main_branch], cwd=self.repo_path)
            return
        self._checkout_upload_branch(normalized_branch)

    def _list_local_personal_branches(self) -> List[str]:
        return self._list_local_branches_with_prefix(self.branch_prefix)

    def _list_local_project_branches(self) -> List[str]:
        return self._list_local_branches_with_prefix(self.project_branch_prefix)

    def _list_local_branches_with_prefix(self, prefix: str) -> List[str]:
        if not (self.repo_path / ".git").exists():
            self._ensure_main_checkout()
        output = self._run_git(
            ["for-each-ref", "--format=%(refname:short)", f"refs/heads/{prefix}", f"refs/remotes/origin/{prefix}"],
            cwd=self.repo_path,
            capture=True,
        )
        local_heads: set[str] = set()
        remote_branches: set[str] = set()
        for raw_line in output.splitlines():
            candidate = raw_line.strip()
            if not candidate:
                continue
            if candidate.startswith("origin/"):
                candidate = candidate.split("/", 1)[1]
                if candidate.startswith(f"{prefix}/"):
                    remote_branches.add(candidate)
            elif candidate.startswith(f"{prefix}/"):
                local_heads.add(candidate)

        # Origin is the source of truth. A local branch head whose remote
        # counterpart is gone (e.g. deleted via SourceTree) is stale - drop it
        # so periodic sync doesn't keep resurrecting it from main, and don't
        # report it for syncing.
        for stale in local_heads - remote_branches:
            self._run_git(["branch", "-D", stale], cwd=self.repo_path)

        return sorted(remote_branches)

    def _catalog_entry_git_paths(self, kind: str, saved_paths: List[str]) -> set[str]:
        definition = CATALOG_DEFINITIONS[kind]
        entry_paths: set[str] = set()
        for saved_path in saved_paths:
            posix_path = PurePosixPath(saved_path)
            entry_paths.add(posix_path.parent.as_posix() if definition.mode == "directories" else saved_path)
        return entry_paths

    def _storage_git_path(self, branch_name: Optional[str], repo_git_path: str) -> str:
        normalized_branch = str(branch_name or self.main_branch).strip() or self.main_branch
        clean_repo_path = repo_git_path.strip()
        if normalized_branch == self.main_branch:
            return clean_repo_path
        return f"{normalized_branch}::{clean_repo_path}"

    def storage_git_path(self, branch_name: Optional[str], repo_git_path: str) -> str:
        """Public wrapper for `_storage_git_path`.

        Callers that persist ``Agent.source_git_path``/``CatalogItem.git_path``
        outside this service (e.g. the agents create/update routes) MUST use
        this to compute the same "branch::path" key that `_upsert_agent_from_git`
        and `_upsert_catalog_item` use, otherwise the git-sync pass that runs
        immediately after an upload will fail to find the just-created row and
        will insert a duplicate instead of updating it.
        """
        return self._storage_git_path(branch_name, repo_git_path)

    def _split_storage_git_path(self, stored_git_path: str) -> tuple[str, str]:
        raw_value = str(stored_git_path or "").strip()
        if "::" in raw_value:
            branch_name, repo_git_path = raw_value.split("::", 1)
            return (branch_name.strip() or self.main_branch, repo_git_path.strip())
        return (self.main_branch, raw_value)

    def _repo_git_path(self, stored_git_path: str) -> str:
        return self._split_storage_git_path(stored_git_path)[1]

    def _git_ref_exists(self, ref: str) -> bool:
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", ref],
            cwd=str(self.repo_path),
            text=True,
            capture_output=True,
            check=False,
        )
        return result.returncode == 0

    def _last_commit_info(self, git_path: str) -> dict:
        output = self._run_git(
            ["log", "-1", "--format=%an%x1f%ae%x1f%H%x1f%cI", "--", git_path],
            cwd=self.repo_path,
            capture=True,
        ).strip()
        if not output:
            return {}
        author_name, author_email, sha, committed_at = (output.split("\x1f") + [None] * 4)[:4]
        return {
            "author_name": author_name or None,
            "author_email": author_email or None,
            "sha": sha or None,
            "committed_at": self._parse_datetime(committed_at),
        }

    def _all_authors(self, git_path: str) -> List[dict]:
        """Return every distinct author across the full commit history of a path.

        Walks all commits that touched ``git_path`` (a file or directory) and
        collects unique authors, preserving order from most-recent to oldest.
        """
        output = self._run_git(
            ["log", "--format=%an%x1f%ae", "--", git_path],
            cwd=self.repo_path,
            capture=True,
        )
        seen: dict[str, dict] = {}
        order: List[str] = []
        for line in output.splitlines():
            line = line.strip()
            if not line:
                continue
            name, _, email = line.partition("\x1f")
            name = name.strip()
            email = email.strip()
            key = (email or name).lower()
            if not key or key in seen:
                continue
            seen[key] = {"name": name or None, "email": email or None}
            order.append(key)
        return [seen[k] for k in order]

    def _dedupe_names_preserve_order(self, names: List[Optional[str]]) -> List[str]:
        """De-duplicate display names case-insensitively, keeping the first
        occurrence's casing and original order (so "Jane Doe" and "jane doe"
        collapse into a single entry instead of showing twice)."""
        seen: set[str] = set()
        result: List[str] = []
        for name in names:
            if not name:
                continue
            cleaned = name.strip()
            key = cleaned.casefold()
            if not cleaned or key in seen:
                continue
            seen.add(key)
            result.append(cleaned)
        return result

    def _dedupe_contributor_entries(self, entries: List[dict]) -> List[dict]:
        """De-duplicate {"name", "email"} contributor dicts case-insensitively by
        name (falling back to email when name is missing), keeping first-seen casing."""
        seen: set[str] = set()
        result: List[dict] = []
        for entry in entries:
            name = (entry.get("name") or "").strip()
            email = (entry.get("email") or "").strip()
            key = (name or email).casefold()
            if not key or key in seen:
                continue
            seen.add(key)
            result.append(entry)
        return result

    def _run_git(self, args: List[str], cwd: Path, capture: bool = False, network: bool = False) -> str:
        env = os.environ.copy()
        env.setdefault("GIT_TERMINAL_PROMPT", "0")
        extra = self._auth_header_args if network else []
        result = subprocess.run(
            ["git", *extra, *args],
            cwd=str(cwd),
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip() or "git command failed"
            raise RuntimeError(detail)
        return result.stdout if capture else ""

    def _to_git_path(self, path: Path) -> str:
        return path.resolve().relative_to(self.repo_path).as_posix()

    def _display_name(self, path: Path) -> str:
        if path.is_dir():
            return path.name
        name = path.name
        for suffix in (".agent.md", ".instructions.md", ".prompt.md", ".md"):
            if name.endswith(suffix):
                return name[: -len(suffix)]
        return path.stem

    def _read_preview(self, path: Path) -> str:
        if path.is_dir():
            # Skill folders typically only have a SKILL.md (no README.md) - check
            # both so frontmatter (author/description) is actually found instead of
            # silently falling back to the placeholder "# {name}" text below.
            for doc_name in ("README.md", "SKILL.md", "README.txt"):
                doc = path / doc_name
                if doc.exists() and doc.is_file():
                    return doc.read_text(encoding="utf-8", errors="replace")
            return f"# {path.name}\n"
        return path.read_text(encoding="utf-8", errors="replace")

    def _read_catalog_summary(self, path: Path) -> str:
        if path.is_file():
            return path.read_text(encoding="utf-8", errors="replace")[:12000]
        chunks = []
        for readme_name in ("README.md", "README.txt", "SKILL.md"):
            readme = path / readme_name
            if readme.exists() and readme.is_file():
                chunks.append(readme.read_text(encoding="utf-8", errors="replace")[:8000])
                break
        files = [child.relative_to(path).as_posix() for child in path.rglob("*") if child.is_file()]
        if files:
            chunks.append("Files:\n" + "\n".join(f"- {name}" for name in files[:80]))
        return "\n\n".join(chunks) or f"Catalog item folder: {path.name}"

    def _read_item_full_text(self, path: Path) -> str:
        """Read the full text of an item for AI analysis.

        For single-file items returns the file. For directory items concatenates the
        README/SKILL doc plus the contents of the contained text/script files (bounded).
        """
        MAX_TOTAL = 16000
        TEXT_SUFFIXES = {
            ".md", ".txt", ".py", ".sh", ".bat", ".ps1", ".js", ".ts", ".json",
            ".yaml", ".yml", ".toml", ".cfg", ".ini", ".rst", "",
        }
        if path.is_file():
            return path.read_text(encoding="utf-8", errors="replace")[:MAX_TOTAL]

        ordered: List[Path] = []
        for readme_name in ("README.md", "SKILL.md", "README.txt"):
            candidate = path / readme_name
            if candidate.exists() and candidate.is_file():
                ordered.append(candidate)
        for child in sorted(path.rglob("*")):
            if (
                child.is_file()
                and child not in ordered
                and not child.name.startswith(".")
                and child.suffix.lower() in TEXT_SUFFIXES
            ):
                ordered.append(child)

        parts: List[str] = []
        total = 0
        for f in ordered:
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            rel = f.relative_to(path).as_posix()
            block = f"### File: {rel}\n{text}\n"
            if total + len(block) > MAX_TOTAL:
                block = block[: max(0, MAX_TOTAL - total)]
            if not block:
                break
            parts.append(block)
            total += len(block)
            if total >= MAX_TOTAL:
                break
        return "\n".join(parts) or f"# {path.name}\n"

    async def _analyze_catalog_item(self, kind: str, name: str, git_path: str, entry_path: Path) -> dict:
        content = await asyncio.to_thread(self._read_catalog_summary, entry_path)
        try:
            result = await LLMService().analyze_catalog_item(kind, name, git_path, content)
            result["source"] = "llm"
            return result
        except Exception:
            result = fallback_catalog_analysis(kind, name, git_path, content)
            result["source"] = "fallback"
            return result

    def _first_meaningful_line(self, content: str) -> Optional[str]:
        for line in content.splitlines():
            clean = line.strip().lstrip("#").strip()
            if clean and not clean.startswith("---"):
                return clean[:500]
        return None

    def _scheduler_export_summary(self, text: str) -> tuple:
        """Extract a (name, description) pair from an AAP scheduler-task export JSON
        (see `panelViewProvider.ts`'s `exportSchedules`: `{aapSchedulerExport, tasks: [...]}`).
        Returns (None, None) if `text` isn't a recognizable scheduler export, so callers
        fall back to the usual filename/frontmatter/AI-analysis logic."""
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, ValueError, TypeError):
            return None, None
        if not isinstance(data, dict):
            return None, None
        tasks = data.get("tasks")
        if not isinstance(tasks, list) or not tasks:
            return None, None
        first = tasks[0] if isinstance(tasks[0], dict) else {}
        name = str(first.get("name") or "").strip() or None
        description = str(first.get("description") or "").strip() or None
        if name and len(tasks) > 1:
            other_names = [str(t.get("name") or "").strip() for t in tasks[1:] if isinstance(t, dict)]
            other_names = [n for n in other_names if n]
            name = f"{name} (+{len(tasks) - 1} more)"
            if not description and other_names:
                description = "Also includes: " + ", ".join(other_names[:5])
        return name, description

    def _extract_frontmatter(self, text: str) -> dict:
        """Parse the leading `---`-delimited YAML frontmatter block, if any."""
        if not text:
            return {}
        stripped = text.lstrip()
        if not stripped.startswith("---"):
            return {}
        parts = stripped.split("---", 2)
        if len(parts) < 3:
            return {}
        try:
            data = yaml.safe_load(parts[1])
        except yaml.YAMLError:
            return {}
        return data if isinstance(data, dict) else {}

    def _frontmatter_author(self, text: str) -> Optional[str]:
        """Return the author declared in an agent/skill/script's own frontmatter metadata.

        Agent files use `metadata.author/contact`, skill files use
        `metadata.author` (both may also appear at the top level). This is
        preferred over the git commit author since it reflects who actually
        owns/maintains the content rather than who last committed it.
        """
        frontmatter = self._extract_frontmatter(text)
        if not frontmatter:
            return None
        metadata = frontmatter.get("metadata")
        candidates = []
        if isinstance(metadata, dict):
            candidates.append(metadata.get("author/contact"))
            candidates.append(metadata.get("author"))
        candidates.append(frontmatter.get("author/contact"))
        candidates.append(frontmatter.get("author"))
        for candidate in candidates:
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        return None

    def _frontmatter_name(self, text: str) -> Optional[str]:
        """Return the `name` declared in the file's own YAML frontmatter (e.g. an agent's
        display name like "JIRA Ticket Analyzer"). This is what the AAP extension reports as
        the agent that was used, and it is often different from the filename the catalog
        otherwise names the item by (e.g. `jira.agent.md`)."""
        frontmatter = self._extract_frontmatter(text)
        if not frontmatter:
            return None
        candidate = frontmatter.get("name")
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()[:255]
        return None

    def _frontmatter_description(self, text: str) -> Optional[str]:
        """Return the `description` field declared in the file's own YAML frontmatter.

        Agent/skill/script files typically declare a top-level `description: "..."`
        that the author wrote themselves. This is a much more reliable fallback than
        guessing from the first line of content when LLM-based analysis is
        unavailable, fails, or returns malformed output.
        """
        frontmatter = self._extract_frontmatter(text)
        if not frontmatter:
            return None
        candidate = frontmatter.get("description")
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()[:500]
        return None

    def _catalog_metadata(self, item: Optional[CatalogItem]) -> dict:
        if item is None:
            return {}
        try:
            meta = json.loads(item.metadata_json) if item.metadata_json else {}
            return meta if isinstance(meta, dict) else {}
        except (json.JSONDecodeError, ValueError, TypeError):
            return {}

    async def list_task_projects(self, kind: str) -> List[str]:
        """Distinct 'project' values (see edit_item_on_main) currently assigned to active
        items of this kind — e.g. for populating the Schedulers page's project filter.
        Deliberately named 'task project' (not just 'project') to avoid confusion with the
        unrelated `projects/<name>` git-branch feature exposed at GET /catalog/projects."""
        result = await self.db.execute(
            select(CatalogItem.metadata_json).where(
                CatalogItem.kind == kind,
                CatalogItem.is_active == True,  # noqa: E712
                # Match list_items' own visibility filter — items on a `projects/<name>`
                # branch aren't shown in this listing, so they must not be suggested here either.
                ~CatalogItem.branch.like(f"{self.project_branch_prefix}/%"),
            )
        )
        # Dedupe case-insensitively (different users may type "Release 1.0" vs
        # "release 1.0" for what's really the same project) — first-seen casing wins.
        projects_by_key: dict = {}
        for (metadata_json,) in result.all():
            if not metadata_json:
                continue
            try:
                meta = json.loads(metadata_json)
            except (json.JSONDecodeError, ValueError, TypeError):
                continue
            project = (meta or {}).get("project") if isinstance(meta, dict) else None
            project = str(project).strip() if project else ""
            if project:
                projects_by_key.setdefault(project.lower(), project)
        return sorted(projects_by_key.values(), key=str.lower)

    async def list_task_tags(self, kind: str) -> List[str]:
        """Distinct freeform category tags (the `CatalogItem.tags` column) currently used
        across active items of this kind — lets the Edit form suggest previously-used tags
        instead of the user retyping the same ones from scratch every time."""
        result = await self.db.execute(
            select(CatalogItem.tags).where(
                CatalogItem.kind == kind,
                CatalogItem.is_active == True,  # noqa: E712
                ~CatalogItem.branch.like(f"{self.project_branch_prefix}/%"),
            )
        )
        tags_by_key: dict = {}
        for (raw_tags,) in result.all():
            if not raw_tags:
                continue
            try:
                tags = json.loads(raw_tags)
            except (json.JSONDecodeError, ValueError, TypeError):
                continue
            if not isinstance(tags, list):
                continue
            for tag in tags:
                tag = str(tag).strip() if tag else ""
                if tag:
                    tags_by_key.setdefault(tag.lower(), tag)
        return sorted(tags_by_key.values(), key=str.lower)

    def _normalize_maturity_status(self, value: Optional[str]) -> str:
        candidate = str(value or "").strip().lower()
        return candidate if candidate in {"new", "trial", "ready"} else "new"

    def _is_certified_branch(self, branch: Optional[str]) -> bool:
        normalized_branch = str(branch or "").strip().lower()
        return normalized_branch in {"", self.main_branch.lower()}

    def _suggested_maturity_status(self, item_name: Optional[str]) -> str:
        name = str(item_name or "").strip()
        if any(pattern.search(name) for pattern in READY_MATURITY_PATTERNS):
            return "ready"
        return "trial"

    def _default_maturity_status(self, branch: Optional[str], item_name: Optional[str] = None) -> str:
        return self._suggested_maturity_status(item_name)

    def _catalog_maturity_tier(self, branch: Optional[str]) -> str:
        if self._is_certified_branch(branch):
            return "certified"
        normalized_branch = str(branch or "").strip().lower()
        if normalized_branch.startswith(f"{self.project_branch_prefix.lower()}/"):
            return "project"
        return "personal"

    def _catalog_maturity_status(self, item: Optional[CatalogItem], meta: Optional[dict] = None) -> str:
        raw_meta = meta if isinstance(meta, dict) else self._catalog_metadata(item)
        branch = item.branch if item else None
        item_name = item.name if item else None
        candidate = str(raw_meta.get("maturity_status") or "").strip().lower()
        if candidate in {"new", "trial", "ready"}:
            # Trust any explicitly persisted status (e.g. from a manual edit) as-is.
            return candidate
        return self._default_maturity_status(branch, item_name)

    async def resolve_version(self, item: CatalogItem) -> str:
        """Public wrapper: resolve the exact version number for a catalog item."""
        return await self._resolve_item_version(item)

    async def _resolve_item_version(self, item: CatalogItem) -> str:
        """Resolve catalog item version from metadata or item content with fallback."""
        # 1) Metadata version if present.
        try:
            meta = json.loads(item.metadata_json) if item.metadata_json else {}
            if isinstance(meta, dict):
                meta_version = meta.get("version")
                if isinstance(meta_version, str) and meta_version.strip():
                    return self._normalize_version_string(meta_version)
        except (json.JSONDecodeError, ValueError, TypeError):
            pass

        # 2) Parse from the file/folder content.
        try:
            path = await asyncio.to_thread(self.resolve_catalog_path, item.git_path)
            preview = await asyncio.to_thread(self._read_preview, path)
            parsed = self._extract_version_from_text(preview)
            if parsed:
                return parsed
        except (RuntimeError, FileNotFoundError):
            pass

        # 3) Deterministic fallback.
        return "v01.01.01"

    def _extract_version_from_text(self, text: str) -> Optional[str]:
        if not text:
            return None
        patterns = [
            r"(?im)^\s*(?:version|ver)\s*[:=]\s*v?(\d{1,3})(?:\.(\d{1,3}))?(?:\.(\d{1,3}))?\b",
            r"(?i)\bv(\d{1,3})\.(\d{1,3})\.(\d{1,3})\b",
            r"(?i)\b(\d{1,3})\.(\d{1,3})\.(\d{1,3})\b",
        ]
        for pat in patterns:
            match = re.search(pat, text)
            if not match:
                continue
            major = int(match.group(1) or 1)
            minor = int(match.group(2) or 1)
            patch = int(match.group(3) or 1)
            return f"v{major:02d}.{minor:02d}.{patch:02d}"
        return None

    def _normalize_version_string(self, value: str) -> str:
        parsed = self._extract_version_from_text(str(value))
        if parsed:
            return parsed
        return "v01.01.01"

    def _has_tags(self, raw_tags: Optional[str]) -> bool:
        if not raw_tags:
            return False
        try:
            parsed = json.loads(raw_tags)
            return isinstance(parsed, list) and any(str(tag).strip() for tag in parsed)
        except (json.JSONDecodeError, ValueError, TypeError):
            return False

    async def _unique_agent_slug(self, base_slug: str) -> str:
        slug = base_slug or "agent"
        counter = 1
        while True:
            result = await self.db.execute(select(Agent).where(Agent.slug == slug))
            if result.scalar_one_or_none() is None:
                return slug
            slug = f"{base_slug}-{counter}"
            counter += 1

    def _validate_kind(self, kind: str) -> None:
        if kind not in CATALOG_KINDS:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown catalog kind")

    def _slug(self, value: str) -> str:
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.lower()).strip("-")
        return slug or "item"

    def _safe_branch_part(self, value: str) -> str:
        safe = re.sub(r"[^a-zA-Z0-9._-]+", "-", value.strip()).strip(".-")
        return safe or "user"

    def _safe_path_part(self, value: str) -> str:
        return self._safe_branch_part(value)

    def _safe_filename(self, value: str) -> str:
        name = PurePosixPath(value.replace("\\", "/")).name
        return self._safe_path_part(name) or "upload.txt"

    def _parse_datetime(self, value: Optional[str]) -> Optional[datetime]:
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None