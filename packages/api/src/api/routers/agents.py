"""Agents router — list available agents."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.database import get_db
from api.dependencies.auth import get_current_user, UserInfo
from api.models.agent import Agent

router = APIRouter(prefix="/api/agents")


class SkillRef(BaseModel):
    slug: str
    description: str = ""


class AgentResponse(BaseModel):
    agent_id: str
    slug: str
    display_name: str
    description: str | None
    category: str
    skills: list[SkillRef]
    workflows: list[SkillRef]


def _parse_refs(raw: str | None) -> list[SkillRef]:
    if not raw:
        return []
    try:
        items = json.loads(raw)
        result = []
        for item in items:
            if isinstance(item, str):
                result.append(SkillRef(slug=item))
            elif isinstance(item, dict):
                result.append(SkillRef(slug=item.get("slug", ""), description=item.get("description", "")))
        return result
    except (json.JSONDecodeError, TypeError):
        return []


@router.get("", response_model=list[AgentResponse])
async def list_agents(
    db: AsyncSession = Depends(get_db),
    _current_user: UserInfo = Depends(get_current_user),
):
    result = await db.execute(select(Agent).order_by(Agent.display_name))
    agents = result.scalars().all()
    return [
        AgentResponse(
            agent_id=a.agent_id,
            slug=a.slug,
            display_name=a.display_name,
            description=a.description,
            category=a.category or "agile-development",
            skills=_parse_refs(a.skills),
            workflows=_parse_refs(a.workflows),
        )
        for a in agents
    ]
