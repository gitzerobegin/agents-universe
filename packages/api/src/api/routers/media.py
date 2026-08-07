"""Media file serving — screenshots and generated images."""
from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from api.database import get_db
from api.dependencies.auth import UserInfo, authorize_conversation, authorize_project, get_current_user
from api.models.conversation import Conversation
from api.models.project import Project

router = APIRouter(prefix="/api/media")

# Whitelist: filenames may only contain alphanumerics, dash, underscore and dots
# (no leading dot — blocks hidden files)
_FILENAME_RE = re.compile(r"^[A-Za-z0-9_\-][A-Za-z0-9_\-.]*$")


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
