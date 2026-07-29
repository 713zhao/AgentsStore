"""
Extension version endpoint — lets the AAP VS Code extension check whether
a newer version is available for download from this store.

Update the VERSION constant and DOWNLOAD_URL whenever a new VSIX is uploaded
to frontend/downloads/.
"""
import asyncio
import json
import os
from datetime import datetime, timezone

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()

# ── Update VERSION when a new VSIX is published to frontend/downloads/. ───────
# ── DOWNLOAD_URL is derived from it, e.g. "0.8.8" -> aap-0.8.8.vsix. ──────────
VERSION = "1.3.69"
DOWNLOAD_URL = f"/downloads/aap-{VERSION}.vsix"
# ──────────────────────────────────────────────────────────────────────────────


@router.get("/extension-version")
async def get_extension_version():
    """
    Returns the latest available AAP extension version and its download URL.
    The AAP extension polls this endpoint to detect when an update is available.
    """
    return {
        "version": VERSION,
        "download_url": DOWNLOAD_URL,
        "name": "AAP — Aumo Assist Panel",
    }


# ---------------------------------------------------------------------------
# Download tracking — records a timestamp every time a user downloads a
# versioned .vsix from the store, so we can show per-version download counts
# and a total download count on the page.
# ---------------------------------------------------------------------------
_DOWNLOADS_FILE = os.path.join(
    os.path.dirname(__file__), "..", "..", "..", "data", "extension_downloads.json"
)
_downloads_lock = asyncio.Lock()


def _load_downloads() -> dict:
    if not os.path.exists(_DOWNLOADS_FILE):
        return {}
    try:
        with open(_DOWNLOADS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def _save_downloads(data: dict) -> None:
    os.makedirs(os.path.dirname(_DOWNLOADS_FILE), exist_ok=True)
    with open(_DOWNLOADS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _stats_from(data: dict) -> dict:
    versions = {
        version: {"count": len(timestamps), "last_downloaded": (timestamps[-1] if timestamps else None)}
        for version, timestamps in data.items()
    }
    total = sum(v["count"] for v in versions.values())
    return {"versions": versions, "total": total}


class RecordDownloadRequest(BaseModel):
    version: str


@router.post("/extension-downloads")
async def record_extension_download(body: RecordDownloadRequest):
    """
    Records that a user downloaded the given AAP extension version (called by
    the frontend right when the user triggers the .vsix download). Appends a
    timestamp for that version and returns the updated per-version + total
    download stats.
    """
    async with _downloads_lock:
        data = _load_downloads()
        data.setdefault(body.version, []).append(
            datetime.now(timezone.utc).isoformat()
        )
        _save_downloads(data)
        return _stats_from(data)


@router.get("/extension-downloads")
async def get_extension_downloads():
    """
    Returns download counts (and last-downloaded timestamp) per AAP extension
    version, plus the total number of downloads across all versions.
    """
    async with _downloads_lock:
        return _stats_from(_load_downloads())
