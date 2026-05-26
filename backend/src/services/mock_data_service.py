"""
Mock data service for development mode.
Provides in-memory agent storage with JSON file persistence when the database is unavailable.
Data is saved to backend/data/mock_agents.json and survives backend restarts.
"""
from typing import List, Optional, Dict
import uuid
import json
import os
from datetime import datetime, timezone

# ─── Persistence helpers ──────────────────────────────────────────────────────

_DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data")
_AGENTS_FILE = os.path.join(_DATA_DIR, "mock_agents.json")
_COMMENTS_FILE = os.path.join(_DATA_DIR, "mock_comments.json")
_LIKES_FILE = os.path.join(_DATA_DIR, "mock_likes.json")
_COLLECTIONS_FILE = os.path.join(_DATA_DIR, "mock_collections.json")


def _ensure_data_dir():
    os.makedirs(_DATA_DIR, exist_ok=True)


def _dt_to_str(v):
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    return v


def _serialize(obj):
    """Recursively convert UUIDs and datetimes to strings for JSON."""
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_serialize(i) for i in obj]
    if isinstance(obj, set):
        return list(obj)
    return _dt_to_str(obj)


def _deserialize_agent(d: dict) -> dict:
    """Convert string UUIDs/datetimes back to proper types in an agent dict."""
    for key in ("id", "author_id"):
        if isinstance(d.get(key), str):
            d[key] = uuid.UUID(d[key])
    for key in ("created_at", "updated_at"):
        if isinstance(d.get(key), str):
            d[key] = datetime.fromisoformat(d[key])
    if isinstance(d.get("author"), dict):
        a = d["author"]
        if isinstance(a.get("id"), str):
            a["id"] = uuid.UUID(a["id"])
        if isinstance(a.get("created_at"), str):
            a["created_at"] = datetime.fromisoformat(a["created_at"])
    return d


def _deserialize_comment(c: dict) -> dict:
    for key in ("id", "agent_id"):
        if isinstance(c.get(key), str):
            c[key] = uuid.UUID(c[key])
    if isinstance(c.get("created_at"), str):
        c["created_at"] = datetime.fromisoformat(c["created_at"])
    return c


def _load_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _save_json(path: str, data):
    _ensure_data_dir()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(_serialize(data), f, indent=2, ensure_ascii=False)


# ─── In-memory stores (loaded from disk on import) ────────────────────────────

_ensure_data_dir()

_raw_agents = _load_json(_AGENTS_FILE, {})
_agents: Dict[str, dict] = {k: _deserialize_agent(v) for k, v in _raw_agents.items()}

_raw_comments = _load_json(_COMMENTS_FILE, {})
_comments: Dict[str, List[dict]] = {
    k: [_deserialize_comment(c) for c in v] for k, v in _raw_comments.items()
}

_raw_likes = _load_json(_LIKES_FILE, {})
_likes: Dict[str, set] = {k: set(v) for k, v in _raw_likes.items()}

_raw_collections = _load_json(_COLLECTIONS_FILE, {})
_collections: Dict[str, set] = {k: set(v) for k, v in _raw_collections.items()}


def _save_all():
    """Persist current state to disk."""
    _save_json(_AGENTS_FILE, _agents)
    _save_json(_COMMENTS_FILE, _comments)
    _save_json(_LIKES_FILE, {k: list(v) for k, v in _likes.items()})


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _make_agent(
    author_id: str,
    author_username: str,
    name: str,
    description: Optional[str] = None,
    manual: Optional[str] = None,
    category: Optional[str] = None,
    repository_url: Optional[str] = None,
    license: str = "MIT",
    contributors: Optional[List[str]] = None,
    attached_files: Optional[List[dict]] = None,
) -> dict:
    agent_id = str(uuid.uuid4())
    now = _now()
    slug = name.lower().replace(" ", "-").replace("_", "-")
    agent = {
        "id": uuid.UUID(agent_id),
        "name": name,
        "slug": slug,
        "description": description or "",
        "manual": manual or "",
        "category": category,
        "repository_url": repository_url,
        "license": license,
        "contributors": contributors or [],
        "attached_files": attached_files or [],
        "like_count": 0,
        "comment_count": 0,
        "is_active": True,
        "created_at": now,
        "updated_at": now,
        "author_id": author_id,
        "author": {
            "id": uuid.UUID(author_id),
            "username": author_username,
            "is_maintainer": False,
            "created_at": now,
        },
    }
    _agents[agent_id] = agent
    _save_json(_AGENTS_FILE, _agents)
    return agent


class MockAgentData:
    """Mock agent data for development/demo purposes — in-memory CRUD."""

    @staticmethod
    def get_sample_agents(search: Optional[str] = None, category: Optional[str] = None) -> List[dict]:
        """Return all active agents with optional search/category filter."""
        agents = [a for a in _agents.values() if a["is_active"]]

        if search:
            s = search.lower()
            agents = [a for a in agents if s in a["name"].lower() or s in (a["description"] or "").lower()]

        if category:
            agents = [a for a in agents if a["category"] == category]

        return agents

    @staticmethod
    def get_agents_by_author(author_id: str) -> List[dict]:
        """Return all active agents for a given author."""
        return [a for a in _agents.values() if a["is_active"] and str(a["author_id"]) == str(author_id)]

    @staticmethod
    def create_agent(
        author_id: str,
        author_username: str,
        name: str,
        description: Optional[str] = None,
        manual: Optional[str] = None,
        category: Optional[str] = None,
        repository_url: Optional[str] = None,
        license: str = "MIT",
        contributors: Optional[List[str]] = None,
        attached_files: Optional[List[dict]] = None,
    ) -> dict:
        """Create a new agent in the in-memory store."""
        return _make_agent(
            author_id=author_id,
            author_username=author_username,
            name=name,
            description=description,
            manual=manual,
            category=category,
            repository_url=repository_url,
            license=license,
            contributors=contributors,
            attached_files=attached_files,
        )

    @staticmethod
    def update_agent(agent_id: str, **kwargs) -> Optional[dict]:
        """Update agent fields. Returns updated agent or None if not found."""
        agent = _agents.get(agent_id)
        if not agent:
            return None
        for key, val in kwargs.items():
            if val is not None and key in agent:
                agent[key] = val
        agent["updated_at"] = _now()
        _save_json(_AGENTS_FILE, _agents)
        return agent

    @staticmethod
    def delete_agent(agent_id: str) -> bool:
        """Soft-delete an agent. Returns True if found."""
        agent = _agents.get(agent_id)
        if not agent:
            return False
        agent["is_active"] = False
        _save_json(_AGENTS_FILE, _agents)
        return True

    @staticmethod
    def get_agent_by_id(agent_id: str) -> Optional[dict]:
        """Return agent by ID (UUID string) or None."""
        return _agents.get(agent_id)

    @staticmethod
    def toggle_like(agent_id: str, user_id: str) -> Optional[dict]:
        """Toggle like for a user on an agent. Returns like status or None if not found."""
        agent = _agents.get(agent_id)
        if not agent:
            return None
        if agent_id not in _likes:
            _likes[agent_id] = set()
        if user_id in _likes[agent_id]:
            _likes[agent_id].discard(user_id)
            agent["like_count"] = max(0, agent["like_count"] - 1)
            result = {"is_favorite": False, "like_count": agent["like_count"]}
        else:
            _likes[agent_id].add(user_id)
            agent["like_count"] += 1
            result = {"is_favorite": True, "like_count": agent["like_count"]}
        _save_json(_AGENTS_FILE, _agents)
        _save_json(_LIKES_FILE, {k: list(v) for k, v in _likes.items()})
        return result

    @staticmethod
    def get_comments(agent_id: str) -> List[dict]:
        """Return comments for an agent, newest first."""
        return list(reversed(_comments.get(agent_id, [])))

    @staticmethod
    def add_comment(agent_id: str, user_id: str, author_username: str, content: str) -> dict:
        """Add a comment to an agent and return it."""
        comment_id = str(uuid.uuid4())
        now = _now()
        comment = {
            "id": uuid.UUID(comment_id),
            "agent_id": uuid.UUID(agent_id),
            "content": content,
            "created_at": now,
            "author_username": author_username,
        }
        if agent_id not in _comments:
            _comments[agent_id] = []
        _comments[agent_id].append(comment)
        # Update comment count on the agent
        if agent_id in _agents:
            _agents[agent_id]["comment_count"] = len(_comments[agent_id])
        _save_json(_AGENTS_FILE, _agents)
        _save_json(_COMMENTS_FILE, _comments)
        return comment

    @staticmethod
    def add_to_collection(user_id: str, agent_id: str) -> bool:
        """Add agent to user's collection. Returns True if added (or already exists)."""
        user_key = str(user_id)
        agent_key = str(agent_id)
        if user_key not in _collections:
            _collections[user_key] = set()
        _collections[user_key].add(agent_key)
        _save_json(_COLLECTIONS_FILE, {k: list(v) for k, v in _collections.items()})
        return True

    @staticmethod
    def get_user_collection(user_id: str) -> List[dict]:
        """Return all agents in user's collection."""
        user_key = str(user_id)
        agent_ids = _collections.get(user_key, set())
        agents = []
        for agent_id in agent_ids:
            if agent_id in _agents and _agents[agent_id]["is_active"]:
                agents.append(_agents[agent_id])
        return agents

    @staticmethod
    def is_in_collection(user_id: str, agent_id: str) -> bool:
        """Check if an agent is in user's collection."""
        user_key = str(user_id)
        agent_key = str(agent_id)
        return agent_key in _collections.get(user_key, set())

