"""
Tests for JWT token generation and validation (T024)
"""
import uuid
import time
import pytest
from datetime import timedelta
from backend.src.security.jwt_handler import create_access_token, decode_access_token
import jwt as pyjwt


def test_create_token_returns_string():
    user_id = uuid.uuid4()
    token, expires_at = create_access_token(user_id)
    assert isinstance(token, str)
    assert len(token) > 0


def test_decode_valid_token():
    user_id = uuid.uuid4()
    token, _ = create_access_token(user_id)
    payload = decode_access_token(token)
    assert payload["sub"] == str(user_id)


def test_token_has_expiry():
    user_id = uuid.uuid4()
    token, expires_at = create_access_token(user_id)
    payload = decode_access_token(token)
    assert "exp" in payload
    assert "iat" in payload


def test_token_has_jti():
    """Token must have a unique ID for revocation support."""
    user_id = uuid.uuid4()
    token, _ = create_access_token(user_id)
    payload = decode_access_token(token)
    assert "jti" in payload


def test_expired_token_raises():
    user_id = uuid.uuid4()
    token, _ = create_access_token(user_id, expires_delta=timedelta(seconds=-1))
    with pytest.raises(pyjwt.ExpiredSignatureError):
        decode_access_token(token)


def test_tampered_token_raises():
    user_id = uuid.uuid4()
    token, _ = create_access_token(user_id)
    tampered = token[:-5] + "XXXXX"
    with pytest.raises(pyjwt.InvalidTokenError):
        decode_access_token(tampered)


def test_two_tokens_have_different_jti():
    """Each token must have a unique JTI."""
    user_id = uuid.uuid4()
    token1, _ = create_access_token(user_id)
    token2, _ = create_access_token(user_id)
    p1 = decode_access_token(token1)
    p2 = decode_access_token(token2)
    assert p1["jti"] != p2["jti"]
