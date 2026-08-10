"""Media file serving and upload — screenshots, generated images, user attachments."""
from __future__ import annotations

import asyncio
import re
import uuid
from pathlib import Path

import aiofiles
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from api.config import get_settings
from api.database import get_db
from api.dependencies.auth import UserInfo, authorize_conversation, authorize_project, get_current_user
from api.models.conversation import Conversation
from api.models.project import Project

router = APIRouter(prefix="/api/media")

# Whitelist: filenames may only contain alphanumerics, dash, underscore and dots
# (no leading dot — blocks hidden files)
_FILENAME_RE = re.compile(r"^[A-Za-z0-9_\-][A-Za-z0-9_\-.]*$")

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
_MIME_BY_SUFFIX = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def _image_size(path: Path) -> tuple[int, int] | None:
    """Read image dimensions with Pillow. Returns None on any failure."""
    try:
        from PIL import Image

        with Image.open(path) as img:
            return img.width, img.height
    except Exception:
        return None


@router.post("/{project_id}/{conversation_id}")
async def upload_media(
    project_id: str,
    conversation_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
    project: Project = Depends(authorize_project),
    conversation: Conversation = Depends(authorize_conversation),
):
    """Upload a user attachment (image or file) into the conversation's media dir.

    Storage name is a server-generated uuid — the client filename is display-only.
    """
    if str(conversation.project_id) != project_id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if ".." in conversation_id or "/" in conversation_id or "\\" in conversation_id or "\x00" in conversation_id:
        raise HTTPException(status_code=400, detail="Invalid conversation ID")

    settings = get_settings()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024

    # Sanitize suffix: alphanumeric only, short (e.g. ".png", ".xlsx") — anything
    # weird is dropped so the stored filename stays server-controlled.
    suffix = Path(file.filename or "").suffix.lower()
    if not suffix or len(suffix) > 16 or not suffix[1:].isalnum():
        suffix = ""
    storage_name = f"{uuid.uuid4().hex}{suffix}"

    from api.paths import resolve_project_fs_path
    try:
        project_path = Path(await resolve_project_fs_path(project_id, db))
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found")

    media_dir = project_path / ".tmp" / "media" / conversation_id
    media_dir.mkdir(parents=True, exist_ok=True)
    dest = media_dir / storage_name

    size = 0
    try:
        async with aiofiles.open(dest, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds the {settings.max_upload_size_mb}MB limit",
                    )
                await out.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    except Exception:
        dest.unlink(missing_ok=True)
        raise

    record = {
        "id": dest.stem,
        "url": f"/api/media/{project_id}/{conversation_id}/{dest.name}",
        "name": (file.filename or dest.name)[:255],
        "media_type": _MIME_BY_SUFFIX.get(suffix, file.content_type or "application/octet-stream"),
        "size": size,
    }
    if suffix in _IMAGE_SUFFIXES:
        dims = await asyncio.to_thread(_image_size, dest)
        if dims:
            record["width"], record["height"] = dims
    return record


@router.get("/{project_id}/{conversation_id}/{filename}")
async def serve_media(
    project_id: str,
    conversation_id: str,
    filename: str,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
    project: Project = Depends(authorize_project),
    conversation: Conversation = Depends(authorize_conversation),
):
    if str(conversation.project_id) != project_id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if ".." in filename or not _FILENAME_RE.match(filename):
        raise HTTPException(status_code=400, detail="Invalid filename")
    if ".." in conversation_id or "/" in conversation_id or "\\" in conversation_id or "\x00" in conversation_id:
        raise HTTPException(status_code=400, detail="Invalid conversation ID")

    from api.paths import resolve_project_fs_path
    try:
        project_path = Path(await resolve_project_fs_path(project_id, db))
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found")

    media_dir = (project_path / ".tmp" / "media" / conversation_id).resolve()
    expected_base = (project_path / ".tmp" / "media").resolve()
    if not media_dir.is_relative_to(expected_base):
        raise HTTPException(status_code=400, detail="Invalid path")

    media_path = (media_dir / filename).resolve()
    if not media_path.is_relative_to(media_dir):
        raise HTTPException(status_code=400, detail="Invalid path")
    if not media_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    suffix = media_path.suffix.lower()
    media_types = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }
    media_type = media_types.get(suffix, "application/octet-stream")
    return FileResponse(str(media_path), media_type=media_type)
