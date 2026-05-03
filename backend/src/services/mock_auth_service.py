"""
Mock authentication service for development mode.
Provides in-memory user storage with JSON file persistence when the database is unavailable.
Data is saved to backend/data/mock_users.json and survives backend restarts.
"""
import uuid
import json
import os
from datetime import datetime, timezone
from typing import Optional, Tuple, Dict
from ..security.jwt_handler import create_access_token
from ..security.password import hash_password, verify_password

# ─── Persistence helpers ────────────────────────────────────────────────────

_DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data")
_USERS_FILE = os.path.join(_DATA_DIR, "mock_users.json")


def _ensure_data_dir():
    os.makedirs(_DATA_DIR, exist_ok=True)


def _dt_to_str(v):
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    return v


def _serialize(obj):
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_serialize(i) for i in obj]
    return _dt_to_str(obj)


def _deserialize_user(u: dict) -> dict:
    if isinstance(u.get("id"), str):
        u["id"] = uuid.UUID(u["id"])
    if isinstance(u.get("created_at"), str):
        u["created_at"] = datetime.fromisoformat(u["created_at"])
    return u


def _load_users() -> Dict[str, dict]:
    try:
        with open(_USERS_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return {k: _deserialize_user(v) for k, v in raw.items()}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_users(users_by_id: Dict[str, dict]):
    _ensure_data_dir()
    with open(_USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(_serialize(users_by_id), f, indent=2, ensure_ascii=False)


# ─── In-memory stores (loaded from disk on import) ──────────────────────────

_ensure_data_dir()

_users_by_id: Dict[str, dict] = _load_users()
# Build secondary indexes from persisted data
_users_by_email: Dict[str, dict] = {u["email"]: u for u in _users_by_id.values()}
_users_by_username: Dict[str, dict] = {u["username"]: u for u in _users_by_id.values() if u.get("username")}


class MockAuthService:
    """In-memory auth service for development (no DB required)."""

    @classmethod
    def get_user_by_id(cls, user_id: str) -> Optional[dict]:
        """Look up a user by their UUID string."""
        return _users_by_id.get(user_id)

    @classmethod
    def register(
        cls,
        email: str,
        password: str,
        username: Optional[str] = None,
    ) -> Tuple[str, datetime, dict]:
        """
        Create a new user in memory and return (jwt_token, expires_at, user).
        Raises ValueError if email is already registered.
        """
        if email in _users_by_email:
            raise ValueError("An account with this email already exists")

        # Auto-derive username from email local part if not provided
        if not username:
            username = email.split("@")[0]

        # Make username unique if already taken
        base = username
        counter = 1
        while username in _users_by_username:
            username = f"{base}{counter}"
            counter += 1

        user_id = uuid.uuid4()
        user = {
            "id": user_id,
            "email": email,
            "username": username,
            "password_hash": hash_password(password),
            "is_maintainer": False,
            "is_active": True,
            "created_at": datetime.now(timezone.utc),
        }
        _users_by_email[email] = user
        _users_by_username[username] = user
        _users_by_id[str(user_id)] = user
        _save_users(_users_by_id)

        token, expires_at = create_access_token(user_id, username=username)
        return token, expires_at, user

    @classmethod
    def login(
        cls,
        identifier: str,
        password: str,
    ) -> Tuple[str, datetime, dict]:
        """
        Authenticate by email or username. Return (jwt_token, expires_at, user).
        Raises ValueError("USER_NOT_FOUND") if the user doesn't exist.
        Raises ValueError("Invalid credentials") if password is wrong.
        """
        user = _users_by_email.get(identifier) or _users_by_username.get(identifier)
        if not user:
            raise ValueError("USER_NOT_FOUND")
        if not verify_password(password, user["password_hash"]):
            raise ValueError("Invalid credentials")

        token, expires_at = create_access_token(user["id"], username=user["username"])
        return token, expires_at, user
