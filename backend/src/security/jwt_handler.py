"""
JWT token generation and validation
"""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
import jwt
from ..config import settings
from ..logging_config import logger


def create_access_token(user_id: uuid.UUID, expires_delta: Optional[timedelta] = None, username: Optional[str] = None) -> tuple[str, datetime]:
    """
    Create a signed JWT access token.
    
    Returns:
        Tuple of (token_string, expiry_datetime)
    """
    if expires_delta is None:
        expires_delta = timedelta(hours=settings.jwt_expiration_hours)

    expire = datetime.now(timezone.utc) + expires_delta

    payload = {
        "sub": str(user_id),
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "jti": str(uuid.uuid4()),  # unique token ID for revocation
    }
    if username:
        payload["username"] = username

    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, expire


def decode_access_token(token: str) -> dict:
    """
    Decode and validate a JWT access token.
    
    Returns:
        Decoded payload dict
    
    Raises:
        jwt.ExpiredSignatureError: Token has expired
        jwt.InvalidTokenError: Token is invalid or tampered
    """
    payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )
    return payload


def get_user_id_from_token(token: str) -> Optional[uuid.UUID]:
    """
    Extract user_id from a JWT token.
    
    Returns:
        UUID if valid, None if invalid
    """
    try:
        payload = decode_access_token(token)
        user_id_str = payload.get("sub")
        if user_id_str is None:
            return None
        return uuid.UUID(user_id_str)
    except (jwt.InvalidTokenError, ValueError) as e:
        logger.warning("Invalid JWT token", error=str(e))
        return None


def is_token_expired(token: str) -> bool:
    """Check if a token is expired without raising exception."""
    try:
        decode_access_token(token)
        return False
    except jwt.ExpiredSignatureError:
        return True
    except jwt.InvalidTokenError:
        return True
