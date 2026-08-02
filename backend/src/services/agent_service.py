"""
Agent service: search, filter, sort, and paginate agents (T041)
Create / update / delete / publish agents (T071)
"""
import json
import re
import uuid
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, and_
from sqlalchemy.orm import selectinload

from ..config import settings
from ..models import Agent, AgentVersion, User, UserAgentInteraction, AgentComment


READY_MATURITY_PATTERNS = (
    re.compile(r"\bjira\b", re.IGNORECASE),
    re.compile(r"\bconfluence\b", re.IGNORECASE),
    re.compile(r"\bgtest\b", re.IGNORECASE),
    re.compile(r"code\s*review", re.IGNORECASE),
)


class AgentService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_agents(
        self,
        search: Optional[str] = None,
        category: Optional[str] = None,
        author: Optional[str] = None,
        installed_by_user_id: Optional["uuid.UUID"] = None,
        sort: str = "newest",
        page: int = 1,
        limit: int = 20,
    ) -> dict:
        """
        Return a paginated, filtered, sorted list of active agents.

        Filters:
          search              – keyword match on name/description
          category            – exact category match
          author              – filter by author username
          installed_by_user_id – only agents installed by this user

        sort options: 'newest', 'popular' (like_count desc), 'name'
        """
        limit = min(limit, 100)
        offset = (page - 1) * limit

        # Start with base query. This endpoint is the general Discover listing,
        # which shows `main`-branch AND `personal/<user>`-branch agents (a
        # personal copy is still "everyone's" content until it's organized under
        # a project) plus branch-less (natively-created, non-git) agents.
        # `projects/<name>`-branch agents are intentionally excluded here - they
        # belong only on the dedicated Project page (get_project_items), not
        # Discover. The by-name dedup below still prefers a main-branch copy
        # over a personal-branch copy when both share a name.
        project_prefix = settings.git_catalog_project_branch_prefix.strip("/")
        query = select(Agent).where(
            Agent.is_active == True,  # noqa: E712
            or_(
                Agent.source_branch.is_(None),
                Agent.source_branch == "",
                ~Agent.source_branch.like(f"{project_prefix}/%"),
            ),
        )
        
        # Only join User if we need to filter by author
        if author:
            query = query.join(User, Agent.author_id == User.id)

        if search:
            term = f"%{search.lower()}%"
            query = query.where(
                or_(
                    func.lower(Agent.name).like(term),
                    func.lower(Agent.description).like(term),
                )
            )

        if category:
            query = query.where(func.lower(Agent.category) == category.lower())

        if author:
            query = query.where(func.lower(User.username) == author.lower())

        if installed_by_user_id is not None:
            installed_subq = (
                select(UserAgentInteraction.agent_id)
                .where(
                    UserAgentInteraction.user_id == installed_by_user_id,
                    UserAgentInteraction.installed_at.is_not(None),
                )
                .scalar_subquery()
            )
            query = query.where(Agent.id.in_(installed_subq))

        if sort == "popular":
            query = query.order_by(Agent.like_count.desc())
        elif sort == "name":
            query = query.order_by(Agent.name.asc())
        else:  # newest
            query = query.order_by(Agent.created_at.desc())

        # Fetch all filtered/sorted rows, then de-duplicate by name so personal
        # copies do not shadow or duplicate main-branch entries on Discover.
        result = await self.db.execute(query)
        raw_agents = list(result.scalars().all())
        by_name: dict[str, Agent] = {}
        for agent in raw_agents:
            key = (agent.name or "").strip().lower()
            if not key:
                continue
            existing = by_name.get(key)
            if existing is None:
                by_name[key] = agent
                continue
            existing_main = _is_main_branch(getattr(existing, "source_branch", None))
            current_main = _is_main_branch(getattr(agent, "source_branch", None))
            if current_main and not existing_main:
                by_name[key] = agent

        deduped_agents = [a for a in raw_agents if (a.name or "").strip().lower() in by_name and by_name[(a.name or "").strip().lower()] is a]
        total = len(deduped_agents)
        agents = deduped_agents[offset:offset + limit]

        # Pre-load author data while still in async context to avoid lazy loading errors
        if agents:
            agent_ids = [a.id for a in agents]
            
            # Load author data
            authors_result = await self.db.execute(
                select(User).where(User.id.in_([a.author_id for a in agents]))
            )
            authors_by_id = {u.id: u for u in authors_result.scalars().all()}
            
            # Load comment counts
            cnt_result = await self.db.execute(
                select(AgentComment.agent_id, func.count(AgentComment.id).label("cnt"))
                .where(AgentComment.agent_id.in_(agent_ids))
                .group_by(AgentComment.agent_id)
            )
            counts = {row.agent_id: row.cnt for row in cnt_result}

            versions_result = await self.db.execute(
                select(AgentVersion)
                .where(AgentVersion.agent_id.in_(agent_ids))
                .order_by(AgentVersion.agent_id.asc(), AgentVersion.created_at.desc())
            )
            latest_versions: dict[uuid.UUID, str] = {}
            for version in versions_result.scalars().all():
                if version.agent_id not in latest_versions:
                    latest_versions[version.agent_id] = version.version_number
            
            # Set all attributes while in async context
            for a in agents:
                a.comment_count = counts.get(a.id, 0)
                # Force-set the author to prevent lazy loading later
                object.__setattr__(a, 'author', authors_by_id.get(a.author_id))
                object.__setattr__(a, 'current_version', latest_versions.get(a.id, 'v01.01.01'))
                _apply_agent_maturity(a)

        return {
            "agents": agents,
            "total": total,
            "page": page,
            "limit": limit,
        }

    async def list_my_agents(
        self,
        author_id: "uuid.UUID",
        page: int = 1,
        limit: int = 20,
    ) -> dict:
        """
        Return this author's own agents, de-duplicated by name so a personal-branch
        copy is hidden once the same agent already exists on the main branch.
        """
        limit = min(limit, 100)
        offset = (page - 1) * limit

        result = await self.db.execute(
            select(Agent)
            .where(Agent.author_id == author_id, Agent.is_active == True)  # noqa: E712
            .options(selectinload(Agent.author))
        )
        raw_agents = list(result.scalars().all())

        by_name: dict[str, Agent] = {}
        for agent in raw_agents:
            key = (agent.name or "").strip().lower()
            if not key:
                continue
            existing = by_name.get(key)
            if existing is None:
                by_name[key] = agent
                continue
            existing_main = _is_main_branch(getattr(existing, "source_branch", None))
            current_main = _is_main_branch(getattr(agent, "source_branch", None))
            if current_main and not existing_main:
                by_name[key] = agent

        deduped_agents = [a for a in raw_agents if (a.name or "").strip().lower() in by_name and by_name[(a.name or "").strip().lower()] is a]
        deduped_agents.sort(key=lambda a: a.created_at, reverse=True)

        total = len(deduped_agents)
        agents = deduped_agents[offset:offset + limit]
        for a in agents:
            _apply_agent_maturity(a)

        return {
            "agents": agents,
            "total": total,
            "page": page,
            "limit": limit,
        }

    async def get_agent_by_id(self, agent_id: uuid.UUID) -> Optional[Agent]:
        """Fetch a single agent with its versions and author loaded."""
        result = await self.db.execute(
            select(Agent)
            .where(Agent.id == agent_id, Agent.is_active == True)  # noqa: E712
            .options(
                selectinload(Agent.versions),
                selectinload(Agent.author),
            )
        )
        agent = result.scalar_one_or_none()
        if agent:
            cnt_result = await self.db.execute(
                select(func.count(AgentComment.id)).where(AgentComment.agent_id == agent_id)
            )
            agent.comment_count = cnt_result.scalar_one() or 0
            if agent.versions:
                latest = sorted(agent.versions, key=lambda v: v.created_at or 0, reverse=True)[0]
                object.__setattr__(agent, 'current_version', latest.version_number)
            else:
                object.__setattr__(agent, 'current_version', 'v01.01.01')
            _apply_agent_maturity(agent)
        return agent

    async def get_agent_by_slug(self, slug: str) -> Optional[Agent]:
        """Fetch agent by its URL slug."""
        result = await self.db.execute(
            select(Agent)
            .where(Agent.slug == slug, Agent.is_active == True)  # noqa: E712
            .options(selectinload(Agent.versions), selectinload(Agent.author))
        )
        agent = result.scalar_one_or_none()
        if agent:
            if agent.versions:
                latest = sorted(agent.versions, key=lambda v: v.created_at or 0, reverse=True)[0]
                object.__setattr__(agent, 'current_version', latest.version_number)
            else:
                object.__setattr__(agent, 'current_version', 'v01.01.01')
            _apply_agent_maturity(agent)
        return agent

    async def create_agent(
        self,
        author_id: uuid.UUID,
        name: str,
        description: str = "",
        manual: str = "",
        category: Optional[str] = None,
        repository_url: Optional[str] = None,
        license: str = "MIT",
        contributors: Optional[List[str]] = None,
        attached_files: Optional[List[dict]] = None,
        agent_file_path: Optional[str] = None,
        skills_file_path: Optional[str] = None,
        tools_file_path: Optional[str] = None,
        initial_version: str = "v01.01.01",
        source_branch: Optional[str] = None,
        maturity_status: Optional[str] = None,
    ) -> Agent:
        """Create a new Agent + initial AgentVersion."""
        slug = _make_slug(name)
        slug = await self._unique_slug(slug)

        agent = Agent(
            id=uuid.uuid4(),
            name=name,
            slug=slug,
            description=description,
            manual=manual,
            author_id=author_id,
            category=category,
            repository_url=repository_url,
            license=license,
            contributors=json.dumps(contributors) if contributors else None,
            attached_files=json.dumps(attached_files) if attached_files else None,
            source_branch=source_branch,
            maturity_status=_normalize_maturity_status(maturity_status or _default_maturity_status_for_branch(source_branch, name)),
            is_active=True,
        )
        self.db.add(agent)
        await self.db.flush()  # populate agent.id

        version = AgentVersion(
            id=uuid.uuid4(),
            agent_id=agent.id,
            version_number=_normalize_version_string(initial_version),
            agent_file_path=agent_file_path,
            skills_file_path=skills_file_path,
            tools_file_path=tools_file_path,
            description=description,
            manual=manual,
            is_active=True,
        )
        self.db.add(version)
        await self.db.commit()
        await self.db.refresh(agent)
        _apply_agent_maturity(agent)
        return agent

    async def update_agent(
        self,
        agent_id: uuid.UUID,
        name: Optional[str] = None,
        description: Optional[str] = None,
        manual: Optional[str] = None,
        category: Optional[str] = None,
        repository_url: Optional[str] = None,
        contributors: Optional[List[str]] = None,
        attached_files: Optional[List[dict]] = None,
        source_git_path: Optional[str] = None,
        source_branch: Optional[str] = None,
        agent_file_path: Optional[str] = None,
        skills_file_path: Optional[str] = None,
        tools_file_path: Optional[str] = None,
        version_number: Optional[str] = None,
        maturity_status: Optional[str] = None,
    ) -> Optional[Agent]:
        """
        Update agent metadata fields.
        If new file paths are provided, create a new AgentVersion.
        Returns the updated Agent or None if not found.
        """
        agent = await self.get_agent_by_id(agent_id)
        if not agent:
            return None

        if name is not None:
            agent.name = name
        if description is not None:
            agent.description = description
        if manual is not None:
            agent.manual = manual
        if category is not None:
            agent.category = category
        if repository_url is not None:
            agent.repository_url = repository_url
        if contributors is not None:
            agent.contributors = json.dumps(contributors) if contributors else None
        if attached_files is not None:
            agent.attached_files = json.dumps(attached_files) if attached_files else None
        if source_git_path is not None:
            agent.source_kind = "agents"
            agent.source_git_path = source_git_path
        if source_branch is not None:
            agent.source_branch = source_branch
        if maturity_status is not None:
            agent.maturity_status = _normalize_maturity_status(maturity_status)

        if agent_file_path is not None:
            new_version_number = _normalize_version_string(version_number) if version_number else await self._next_version(agent_id)
            new_version = AgentVersion(
                id=uuid.uuid4(),
                agent_id=agent_id,
                version_number=new_version_number,
                agent_file_path=agent_file_path,
                skills_file_path=skills_file_path,
                tools_file_path=tools_file_path,
                description=agent.description,
                manual=agent.manual,
                is_active=True,
            )
            self.db.add(new_version)

        await self.db.commit()
        await self.db.refresh(agent)
        _apply_agent_maturity(agent)
        return agent

    async def delete_agent(self, agent_id: uuid.UUID) -> bool:
        """Soft-delete an agent by setting is_active=False. Returns True if found."""
        agent = await self.get_agent_by_id(agent_id)
        if not agent:
            return False
        agent.is_active = False
        await self.db.commit()
        return True

    async def _unique_slug(self, base_slug: str) -> str:
        """Append a counter suffix until the slug is unique in the DB."""
        slug = base_slug
        counter = 1
        while True:
            existing = await self.db.execute(
                select(Agent).where(Agent.slug == slug)
            )
            if not existing.scalar_one_or_none():
                return slug
            slug = f"{base_slug}-{counter}"
            counter += 1

    async def _next_version(self, agent_id: uuid.UUID) -> str:
        """Return next patch version in vMM.mm.pp format."""
        result = await self.db.execute(
            select(AgentVersion.version_number)
            .where(AgentVersion.agent_id == agent_id)
            .order_by(AgentVersion.created_at.desc())
            .limit(1)
        )
        latest = result.scalar_one_or_none()
        major, minor, patch = _parse_version_triplet(latest)
        patch += 1
        return _format_version(major, minor, patch)


def _keyword_matches(text: Optional[str], term: str) -> bool:
    """Pure-Python keyword check used in unit tests (no DB needed)."""
    if not text:
        return False
    return term.lower() in text.lower()


def _get_attr(obj, name: str, default: str = "") -> str:
    """Get attribute from an object or dict (supports both SimpleNamespace and dicts)."""
    if isinstance(obj, dict):
        return obj.get(name, default) or default
    return getattr(obj, name, default) or default


def search_agents_in_memory(agents: list, search: str) -> list:
    """Filter a plain list of dicts/objects by keyword (used in unit tests)."""
    if not search:
        return agents
    return [
        a for a in agents
        if _keyword_matches(_get_attr(a, "name"), search)
        or _keyword_matches(_get_attr(a, "description"), search)
    ]


def filter_agents_in_memory(
    agents: list,
    category: Optional[str] = None,
    author: Optional[str] = None,
) -> list:
    """Filter a plain list by category and/or author username (used in unit tests)."""
    result = agents
    if category:
        result = [a for a in result if _get_attr(a, "category").lower() == category.lower()]
    if author:
        result = [a for a in result if _get_attr(a, "author_username").lower() == author.lower()]
    return result


def _make_slug(name: str) -> str:
    """Convert an agent name to a URL-safe slug."""
    slug = name.lower()
    slug = re.sub(r"[^a-z0-9\s\-]", "", slug)
    slug = re.sub(r"\s+", "-", slug).strip("-")
    return slug or "agent"


def _parse_version_triplet(value: Optional[str]) -> tuple[int, int, int]:
    if not value:
        return (1, 1, 0)
    txt = str(value).strip()
    txt = txt[1:] if txt.lower().startswith("v") else txt
    m = re.search(r"(\d{1,3})(?:\.(\d{1,3}))?(?:\.(\d{1,3}))?", txt)
    if not m:
        return (1, 1, 0)
    major = int(m.group(1) or 1)
    minor = int(m.group(2) or 1)
    patch = int(m.group(3) or 0)
    return (major, minor, patch)


def _format_version(major: int, minor: int, patch: int) -> str:
    return f"v{major:02d}.{minor:02d}.{patch:02d}"


def _normalize_version_string(value: Optional[str]) -> str:
    major, minor, patch = _parse_version_triplet(value)
    return _format_version(major, minor, patch)


def _normalize_maturity_status(value: Optional[str]) -> str:
    candidate = str(value or "").strip().lower()
    return candidate if candidate in {"new", "trial", "ready"} else "new"


def _suggested_maturity_status_for_name(name: Optional[str]) -> str:
    candidate = str(name or "").strip()
    if any(pattern.search(candidate) for pattern in READY_MATURITY_PATTERNS):
        return "ready"
    return "trial"


def _default_maturity_status_for_branch(branch: Optional[str], name: Optional[str] = None) -> str:
    return _suggested_maturity_status_for_name(name)


def _maturity_tier_from_branch(branch: Optional[str]) -> str:
    if branch in {None, "", "main"}:
        return "certified"
    project_prefix = settings.git_catalog_project_branch_prefix.strip("/").lower()
    if str(branch).strip().lower().startswith(f"{project_prefix}/"):
        return "project"
    return "personal"


def _is_main_branch(branch: Optional[str]) -> bool:
    return (branch or "").strip().lower() in {"", "main"}


def _apply_agent_maturity(agent) -> None:
    branch = getattr(agent, "source_branch", None)
    raw_status = str(getattr(agent, "maturity_status", None) or "").strip().lower()
    if raw_status in {"new", "trial", "ready"}:
        # Trust any explicitly persisted status (e.g. from a manual edit) as-is.
        status = raw_status
    else:
        status = _default_maturity_status_for_branch(branch, getattr(agent, "name", None))
    object.__setattr__(agent, "maturity_status", status)
    object.__setattr__(agent, "maturity_tier", _maturity_tier_from_branch(branch))
