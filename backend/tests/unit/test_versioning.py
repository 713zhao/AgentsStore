"""
Unit tests for semantic versioning logic (T079).
Tests: version bumping (patch/minor/major), rollback helpers.
"""
import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _bump(version: str, bump_type: str) -> str:
    from backend.src.services.versioning_service import VersioningService
    return VersioningService.bump_version(version, bump_type)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_bump_patch():
    assert _bump("1.0.0", "patch") == "1.0.1"


def test_bump_minor():
    assert _bump("1.0.0", "minor") == "1.1.0"


def test_bump_major():
    assert _bump("1.0.0", "major") == "2.0.0"


def test_bump_patch_from_non_zero():
    assert _bump("2.3.4", "patch") == "2.3.5"


def test_bump_minor_resets_patch():
    assert _bump("1.2.9", "minor") == "1.3.0"


def test_bump_major_resets_minor_and_patch():
    assert _bump("3.4.5", "major") == "4.0.0"


def test_bump_unknown_type_raises():
    with pytest.raises(ValueError, match="bump_type"):
        _bump("1.0.0", "hotfix")


def test_bump_invalid_version_raises():
    with pytest.raises(ValueError, match="version"):
        _bump("not-a-version", "patch")


def test_next_version_from_list():
    from backend.src.services.versioning_service import VersioningService
    versions = ["1.0.0", "1.0.1", "1.1.0"]
    assert VersioningService.next_patch_version(versions) == "1.1.1"


def test_next_version_from_empty_list():
    from backend.src.services.versioning_service import VersioningService
    assert VersioningService.next_patch_version([]) == "1.0.0"
