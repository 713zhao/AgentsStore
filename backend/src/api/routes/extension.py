"""
Extension version endpoint — lets the AAP VS Code extension check whether
a newer version is available for download from this store.

Update the VERSION constant and DOWNLOAD_URL whenever a new VSIX is uploaded
to frontend/downloads/.
"""
from fastapi import APIRouter

router = APIRouter()

# ── Update these two values when a new VSIX is published ──────────────────────
VERSION = "0.8.1"
DOWNLOAD_URL = "/downloads/aap-0.8.1.vsix"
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
