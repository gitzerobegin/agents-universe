"""Project management router."""
from __future__ import annotations

import asyncio
import logging
import re
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel

_log = logging.getLogger("agents_universe.projects")
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.database import get_db
from api.dependencies.auth import UserInfo, authorize_project, get_current_user
from api.models.project import Project
from api.paths import KNOWLEDGE_TEMPLATE_DIR, PROJECTS_ROOT, PACKAGE_ROOT
from api.project_categories import DEFAULT_CATEGORY, get_categories, get_category, get_template_slugs

router = APIRouter(prefix="/api/projects")


def _to_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9-]", "-", name.lower().strip()).strip("-")[:50] or "project"


class ProjectCreateBody(BaseModel):
    display_name: str
    category: str = DEFAULT_CATEGORY


class ProjectDeleteBody(BaseModel):
    confirmation: str


def _error(exc) -> HTTPException:
    return HTTPException(
        status_code=exc.status,
        detail={
            "code": exc.code,
            "message": exc.message,
            "deletion_id": getattr(exc, "deletion_id", None),
            "retryable": getattr(exc, "retryable", False),
        },
    )


async def _serialize_project(project: Project, db: AsyncSession, user_id: str) -> dict:
    child = await db.execute(select(Project.project_id).where(Project.parent_id == project.project_id).limit(1))
    category = project.category or DEFAULT_CATEGORY
    return {
        "project_id": str(project.project_id),
        "slug": project.slug,
        "display_name": project.display_name,
        "description": project.description,
        "category": category,
        "category_label": (get_category(category) or {}).get("label", category),
        "parent_id": str(project.parent_id) if project.parent_id else None,
        "can_delete": project.created_by is not None and project.created_by == user_id and child.first() is None,
        "fs_path": str(PROJECTS_ROOT / project.slug),
    }


@router.post("")
async def create_project(
    body: ProjectCreateBody,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
):
    """Create a new project with initialized knowledge from templates."""
    # 0. Validate category before any DB/filesystem writes
    category = body.category or DEFAULT_CATEGORY
    if get_category(category) is None:
        valid = [c["slug"] for c in get_categories()]
        raise HTTPException(
            status_code=400,
            detail={
                "code": "unknown_category",
                "message": f"未知项目分类: '{category}',可选: {', '.join(valid)}",
                "valid_categories": valid,
            },
        )

    # 1. Generate unique slug
    base_slug = _to_slug(body.display_name)
    slug = base_slug
    suffix = 1
    while True:
        existing = await db.execute(
            select(Project).where(Project.slug == slug)
        )
        if not existing.scalar_one_or_none():
            break
        suffix += 1
        slug = f"{base_slug}-{suffix}"

    # 2. Compute filesystem path
    fs_path = PROJECTS_ROOT / slug

    # 3. Insert project record — commit DB first to release locks quickly
    project = Project(
        slug=slug,
        display_name=body.display_name,
        category=category,
        created_by=current_user.user_id,
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)

    # 4. Create directories and copy templates AFTER commit (no lock held)
    def _init_filesystem() -> Path:
        knowledge_dir = fs_path / "knowledge"
        knowledge_dir.mkdir(parents=True, exist_ok=True)
        tests_dir = fs_path / "tests"
        tests_dir.mkdir(parents=True, exist_ok=True)
        (fs_path / ".tmp" / "media").mkdir(parents=True, exist_ok=True)
        (fs_path / ".tmp" / "work").mkdir(parents=True, exist_ok=True)
        # Project-scoped agent definitions, skills, and workflows
        (fs_path / "agents").mkdir(parents=True, exist_ok=True)
        (fs_path / "skills").mkdir(parents=True, exist_ok=True)
        (fs_path / "workflows").mkdir(parents=True, exist_ok=True)

        # Copy test scaffold (package.json, playwright.config.ts, tsconfig.json)
        scaffold_dir = PACKAGE_ROOT / "scaffold" / "tests"
        if scaffold_dir.exists():
            for f in scaffold_dir.iterdir():
                if f.is_file():
                    dest = tests_dir / f.name
                    if not dest.exists():
                        shutil.copy2(f, dest)

        if KNOWLEDGE_TEMPLATE_DIR.exists():
            import frontmatter
            allowed = get_template_slugs(category)  # None = 全量拷贝(software 默认)
            for template_file in KNOWLEDGE_TEMPLATE_DIR.rglob("*.md"):
                post = frontmatter.loads(template_file.read_text("utf-8"))
                slug_val = post.metadata.get("slug")
                if allowed is not None:
                    if slug_val:
                        if slug_val not in allowed:
                            continue
                    elif not any(
                        t == template_file.stem or t.endswith(f"/{template_file.stem}")
                        for t in allowed
                    ):
                        continue  # 无 slug 时按文件名 stem 容错匹配
                if slug_val:
                    dest = knowledge_dir / f"{slug_val}.md"
                else:
                    rel = template_file.relative_to(KNOWLEDGE_TEMPLATE_DIR)
                    dest = knowledge_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(template_file, dest)
        return knowledge_dir

    knowledge_dir = await asyncio.to_thread(_init_filesystem)

    # 5. Index knowledge files, then reset scores to 0 for fresh templates
    project_id = str(project.project_id)
    try:
        from agent_core.knowledge.index import index_directory
        from api.database import AsyncSessionLocal
        from sqlalchemy import text

        async with AsyncSessionLocal() as index_db:
            await index_directory(knowledge_dir, project_id, index_db)
            await index_db.execute(
                text("UPDATE knowledge_metadata SET completeness_score = 0, coverage_breadth = 0, recency_score = 0 WHERE project_id = :pid"),
                {"pid": project_id},
            )
            await index_db.commit()
    except Exception:
        _log.warning("Knowledge auto-index failed for project %s", project_id, exc_info=True)

    serialized = await _serialize_project(project, db, current_user.user_id)
    serialized["onboarding_recommended"] = True
    return serialized


@router.get("")
async def list_projects(
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
):
    """List all active projects (shared across all users)."""
    _log.info(
        "list_projects called by user=%s (%s)",
        current_user.user_id, current_user.display_name,
    )
    result = await db.execute(
        select(Project)
        .where(Project.is_active == True)  # noqa: E712
        .order_by(Project.created_at.asc())
    )
    projects = result.scalars().all()
    _log.info(
        "list_projects returning %d projects: %s",
        len(projects),
        [(p.slug, p.created_by, p.is_active) for p in projects],
    )
    return [await _serialize_project(p, db, current_user.user_id) for p in projects]


def _all_template_count() -> int:
    if not KNOWLEDGE_TEMPLATE_DIR.exists():
        return 0
    return sum(1 for _ in KNOWLEDGE_TEMPLATE_DIR.rglob("*.md"))


# NOTE: must stay registered before GET /{project_id} (bare-str path param).
@router.get("/categories")
async def list_categories(current_user: UserInfo = Depends(get_current_user)):
    """List available project categories for the creation dialog."""
    return [
        {
            "slug": c["slug"],
            "label": c["label"],
            "description": c["description"],
            "template_count": len(get_template_slugs(c["slug"]) or _all_template_count()),
        }
        for c in get_categories()
    ]


@router.get("/{project_id}")
async def get_project(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    project: Project = Depends(authorize_project),
    current_user: UserInfo = Depends(get_current_user),
):
    return await _serialize_project(project, db, current_user.user_id)


@router.get("/{project_id}/mcp-servers")
async def list_mcp_servers(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    project: Project = Depends(authorize_project),
    current_user: UserInfo = Depends(get_current_user),
):
    """Return the project's MCP server catalog (metadata only, never secrets).

    Reads ``{PROJECTS_ROOT}/{slug}/knowledge/integrations/mcp-servers.md``
    through the same parser the agent runtime uses, so the UI always shows
    what agents would actually connect to. Disabled servers are included
    with their ``enabled`` flag so the UI can show them as "停用".

    Sensitive fields (``headers``, auth value templates) are never returned;
    each server's ``auth.secret_ref`` is checked against project_secrets /
    user_tokens to report whether its credential is already configured.
    """
    from agent_core.tools._mcp_catalog import load_mcp_servers_from_dir
    from api.models.project_secret import ProjectSecret
    from api.models.user import UserToken

    catalog_path = (
        PROJECTS_ROOT / project.slug / "knowledge" / "integrations" / "mcp-servers.md"
    )
    servers = await asyncio.to_thread(
        load_mcp_servers_from_dir, catalog_path, True
    )

    refs = set()
    for cfg in servers.values():
        auth = cfg.get("auth")
        if isinstance(auth, dict) and auth.get("secret_ref"):
            refs.add(auth["secret_ref"])
    configured_refs: set[str] = set()
    if refs:
        ps_result = await db.execute(
            select(ProjectSecret.service_key).where(
                ProjectSecret.project_id == project.project_id,
                ProjectSecret.service_key.in_(refs),
                ProjectSecret.is_active == True,  # noqa: E712
            )
        )
        configured_refs.update(row[0] for row in ps_result.fetchall())
        ut_result = await db.execute(
            select(UserToken.service_key).where(
                UserToken.user_id == current_user.user_id,
                UserToken.service_key.in_(refs),
            )
        )
        configured_refs.update(row[0] for row in ut_result.fetchall())

    out = []
    for slug, cfg in servers.items():
        # Catalog entries are user-written YAML: auth/tools may be any type
        # (e.g. `auth: none`), so guard before .get() to avoid 500 on bad data.
        auth = cfg.get("auth")
        auth = auth if isinstance(auth, dict) else {}
        tools = cfg.get("tools")
        tools = tools if isinstance(tools, dict) else {}
        out.append({
            # Show the slug as written in the catalog file (the dict key is
            # the sanitized runtime variant used for mcp__<slug>__* tools).
            "slug": cfg.get("slug") or slug,
            "name": cfg.get("name") or slug,
            "url": cfg.get("url"),
            "transport": cfg.get("transport", "auto"),
            "enabled": bool(cfg.get("enabled", True)),
            "auth_type": auth.get("type", "none"),
            "secret_ref": auth.get("secret_ref"),
            "has_secret": bool(
                auth.get("secret_ref") and auth["secret_ref"] in configured_refs
            ),
            "tool_allowlist": tools.get("allowlist") or [],
            "tool_denylist": tools.get("denylist") or [],
        })
    return out


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project_route(
    project_id: str,
    body: ProjectDeleteBody,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: UserInfo = Depends(get_current_user),
):
    from api.services.project_deletion import DeletionError, delete_project
    try:
        await delete_project(db, project_id, current_user.user_id, body.confirmation)
    except DeletionError as exc:
        raise _error(exc) from exc
    cache = getattr(request.app.state, "knowledge_cache", None)
    if cache is not None:
        cache.invalidate(project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
