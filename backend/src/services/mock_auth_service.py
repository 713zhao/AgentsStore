"""
Mock authentication service for development mode.
Provides in-memory user storage when the database is unavailable.
"""
import uuid
from datetime import datetime, timezone
from typing import Optional, Tuple, Dict
from ..security.jwt_handler import create_access_token
from ..security.password import hash_password, verify_password

# In-memory user stores  {key -> user dict}
_users_by_email: Dict[str, dict] = {}
_users_by_username: Dict[str, dict] = {}


class MockAuthService:
    """In-memory auth service for development (no DB required)."""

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

        token, expires_at = create_access_token(user_id)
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

        token, expires_at = create_access_token(user["id"])
        return token, expires_at, user
