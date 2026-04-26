"""
Tests for password hashing utilities (T023)
"""
import pytest
from backend.src.security.password import hash_password, verify_password


def test_hash_password_returns_string():
    hashed = hash_password("TestPassword1")
    assert isinstance(hashed, str)
    assert len(hashed) > 0


def test_hash_not_equal_to_plain():
    plain = "TestPassword1"
    hashed = hash_password(plain)
    assert hashed != plain


def test_verify_correct_password():
    plain = "TestPassword1"
    hashed = hash_password(plain)
    assert verify_password(plain, hashed) is True


def test_verify_wrong_password():
    hashed = hash_password("TestPassword1")
    assert verify_password("WrongPassword1", hashed) is False


def test_two_hashes_of_same_password_are_different():
    """Bcrypt uses random salt — same password produces different hashes."""
    plain = "TestPassword1"
    h1 = hash_password(plain)
    h2 = hash_password(plain)
    assert h1 != h2
    # But both verify correctly
    assert verify_password(plain, h1) is True
    assert verify_password(plain, h2) is True


def test_bcrypt_rounds():
    """Verify bcrypt is using the expected number of rounds (cost factor)."""
    from backend.src.security.password import BCRYPT_ROUNDS
    assert BCRYPT_ROUNDS >= 12, "bcrypt rounds should be at least 12 for security"
