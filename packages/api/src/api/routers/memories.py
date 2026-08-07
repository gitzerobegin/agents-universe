"""Memory management router — personal + episodic + session layers."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.database import get_db
from api.dependencies.auth import UserInfo, authorize_conversation, authorize_project, get_current_user
from api.models.conversation import Conversation
from api.models.memory import EpisodicMemory, PersonalMemory
from api.models.project import Project

router = APIRouter(prefix="/api/projects/{project_id}")


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class PersonalMemoryCreate(BaseModel):
    content: str
    tags: list[str] | None = None
    scope: str = "project"  # "project" | "global"


class PersonalMemoryUpdate(BaseModel):
    content: str | None = None
    tags: list[str] | None = None


# ---------------------------------------------------------------------------
# Personal Memory endpoints
# ---------------------------------------------------------------------------


@router.get("/memories/personal")
async def list_personal_memories(
    project_id: str,
    tag: str | None = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
    project: Project = Depends(authorize_project),
):
    limit = min(limit, 100)
    query = (
        select(PersonalMemory)
        .where(
            PersonalMemory.user_id == current_user.user_id,
            (PersonalMemory.project_id == project_id) | (PersonalMemory.project_id == None),  # noqa: E711
            PersonalMemory.is_archived == False,  # noqa: E712
        )
        .order_by(PersonalMemory.created_at.desc())
    )
    if tag:
        query = query.where(PersonalMemory.tags.contains(f'"{tag}"'))
    query = query.offset(offset).limit(limit)

    result = await db.execute(query)
    memories = result.scalars().all()

    out = []
    for m in memories:
        try:
            tags = json.loads(m.tags) if m.tags else []
        except (json.JSONDecodeError, TypeError):
            tags = []
        out.append({
            "memory_id": m.memory_id,
            "content": m.content,
            "tags": tags,
            "created_by": m.created_by,
            "created_at": m.created_at.isoformat() if m.created_at else None,
            "updated_at": m.updated_at.isoformat() if m.updated_at else None,
            "project_id": m.project_id,
        })
    return out


@router.post("/memories/personal", status_code=201)
async def create_personal_memory(
    project_id: str,
    body: PersonalMemoryCreate,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
    project: Project = Depends(authorize_project),
):
    mem = PersonalMemory(
        user_id=current_user.user_id,
        project_id=None if body.scope == "global" else project_id,
        content=body.content,
        tags=json.dumps(body.tags) if body.tags else None,
        created_by="user",
    )
    db.add(mem)
    await db.flush()
    return {
        "memory_id": mem.memory_id,
        "content": mem.content,
        "tags": body.tags or [],
        "created_by": mem.created_by,
        "created_at": mem.created_at.isoformat() if mem.created_at else None,
        "project_id": mem.project_id,
    }


@router.put("/memories/personal/{memory_id}")
async def update_personal_memory(
    project_id: str,
    memory_id: str,
    body: PersonalMemoryUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
    project: Project = Depends(authorize_project),
):
    result = await db.execute(
        select(PersonalMemory).where(
            PersonalMemory.memory_id == memory_id,
            PersonalMemory.user_id == current_user.user_id,
            (PersonalMemory.project_id == project_id) | (PersonalMemory.project_id == None),  # noqa: E711
        )
    )
    mem = result.scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="Memory not found")

    if body.content is not None:
        mem.content = body.content
    if body.tags is not None:
        mem.tags = json.dumps(body.tags)
    mem.updated_at = datetime.now(timezone.utc)
    await db.flush()
    return {"memory_id": mem.memory_id, "updated": True}


@router.delete("/memories/personal/{memory_id}")
async def archive_personal_memory(
    project_id: str,
    memory_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
    project: Project = Depends(authorize_project),
):
    result = await db.execute(
        select(PersonalMemory).where(
            PersonalMemory.memory_id == memory_id,
            PersonalMemory.user_id == current_user.user_id,
            (PersonalMemory.project_id == project_id) | (PersonalMemory.project_id == None),  # noqa: E711
        )
    )
    mem = result.scalar_one_or_none()
    if not mem:
        raise HTTPException(status_code=404, detail="Memory not found")

    mem.is_archived = True
    await db.flush()
    return {"memory_id": memory_id, "archived": True}


# ---------------------------------------------------------------------------
# Episodic Memory endpoints
# ---------------------------------------------------------------------------


@router.get("/memories/episodic")
async def list_episodic_memories(
    project_id: str,
    limit: int = 20,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
    project: Project = Depends(authorize_project),
):
    limit = min(limit, 50)
    query = (
        select(EpisodicMemory)
        .where(
            EpisodicMemory.user_id == current_user.user_id,
            EpisodicMemory.project_id == project_id,
        )
        .order_by(EpisodicMemory.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    result = await db.execute(query)
    episodes = result.scalars().all()

    out = []
    for ep in episodes:
        try:
            key_findings = json.loads(ep.key_findings) if ep.key_findings else []
        except (json.JSONDecodeError, TypeError):
            key_findings = []
        try:
            open_questions = json.loads(ep.open_questions) if ep.open_questions else []
        except (json.JSONDecodeError, TypeError):
            open_questions = []
        out.append({
            "episode_id": ep.episode_id,
            "conversation_id": ep.conversation_id,
            "summary": ep.summary,
            "key_findings": key_findings,
            "open_questions": open_questions,
            "generated_by": ep.generated_by,
            "created_at": ep.created_at.isoformat() if ep.created_at else None,
        })
    return out


@router.get("/memories/episodic/{episode_id}")
async def get_episodic_memory(
    project_id: str,
    episode_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
    project: Project = Depends(authorize_project),
):
    result = await db.execute(
        select(EpisodicMemory).where(
            EpisodicMemory.episode_id == episode_id,
            EpisodicMemory.user_id == current_user.user_id,
            EpisodicMemory.project_id == project_id,
        )
    )
    ep = result.scalar_one_or_none()
    if not ep:
        raise HTTPException(status_code=404, detail="Episode not found")

    try:
        key_findings = json.loads(ep.key_findings) if ep.key_findings else []
    except (json.JSONDecodeError, TypeError):
        key_findings = []
    try:
        open_questions = json.loads(ep.open_questions) if ep.open_questions else []
    except (json.JSONDecodeError, TypeError):
        open_questions = []

    return {
        "episode_id": ep.episode_id,
        "conversation_id": ep.conversation_id,
        "summary": ep.summary,
        "key_findings": key_findings,
        "open_questions": open_questions,
        "generated_by": ep.generated_by,
        "created_at": ep.created_at.isoformat() if ep.created_at else None,
    }


# ---------------------------------------------------------------------------
# Session Memory endpoint (reads from in-memory storage)
# ---------------------------------------------------------------------------


@router.get("/memories/session/{conversation_id}")
async def get_session_memories(
    project_id: str,
    conversation_id: str,
    project: Project = Depends(authorize_project),
    conversation: Conversation = Depends(authorize_conversation),
):
    if str(conversation.project_id) != project_id:
        raise HTTPException(status_code=404, detail="Conversation not found")

    from api.websocket.manager import manager
    return manager.get_session_memories(conversation_id)
