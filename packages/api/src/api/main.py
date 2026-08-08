"""FastAPI application factory."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .database import engine
from .logging_setup import setup_logging
from .middleware.logging import StructuredLoggingMiddleware

settings = get_settings()
setup_logging()


async def _sync_agents(agents_dir: str) -> None:
    """Upsert agent definitions from *.agent.md files into the agents table."""
    import json
    import logging
    from pathlib import Path
    import frontmatter
    from sqlalchemy import select
    from .database import AsyncSessionLocal
    from .models.agent import Agent

    log = logging.getLogger("agents_universe.startup")
    agents_path = Path(agents_dir)
    if not agents_path.exists():
        log.warning("agents_dir %s not found, skipping agent sync", agents_dir)
        return

    async with AsyncSessionLocal() as session:
        seen_slugs: set[str] = set()

        for md_file in sorted(agents_path.glob("*.agent.md")):
            try:
                post = frontmatter.load(str(md_file))
                slug = post.get("slug")
                if not slug:
                    continue

                seen_slugs.add(slug)
                result = await session.execute(select(Agent).where(Agent.slug == slug))
                agent = result.scalar_one_or_none()

                def _j(v):
                    return json.dumps(v) if v else None

                attrs = dict(
                    display_name=post.get("display_name", slug),
                    description=post.get("description"),
                    category=post.get("category") or "agile-development",
                    definition_path=str(md_file),
                    tools=_j(post.get("tools", [])),
                    skills=_j(post.get("skills", [])),
                    workflows=_j(post.get("workflows", [])),
                )
                if agent is None:
                    agent = Agent(slug=slug, is_system=True, **attrs)
                    session.add(agent)
                    log.info("Registered agent: %s", slug)
                else:
                    for k, v in attrs.items():
                        setattr(agent, k, v)
            except Exception:
                log.exception("Failed to sync agent %s", md_file)

        # Remove system agents whose definition files no longer exist.
        # NULL out agent_id on referencing conversations first to avoid FK conflicts.
        from sqlalchemy import delete, update
        from .models.conversation import Conversation

        if seen_slugs:
            stale = (await session.execute(
                select(Agent).where(Agent.is_system == True, Agent.slug.notin_(seen_slugs))
            )).scalars().all()
        else:
            stale = (await session.execute(
                select(Agent).where(Agent.is_system == True)
            )).scalars().all()

        for stale_agent in stale:
            await session.execute(
                update(Conversation)
                .where(Conversation.agent_id == stale_agent.agent_id)
                .values(agent_id=None)
            )
            await session.delete(stale_agent)
            log.info("Removed stale agent: %s", stale_agent.slug)

        await session.commit()


_LLM_NO_PROXY_HOSTS = "api.openai.com,api.anthropic.com,generativelanguage.googleapis.com"


def _apply_proxy_settings() -> None:
    import os
    if settings.https_proxy:
        os.environ.setdefault("HTTPS_PROXY", settings.https_proxy)
        os.environ.setdefault("HTTP_PROXY", settings.https_proxy)
    no_proxy_parts = [
        settings.no_proxy or "",
        settings.app_no_proxy or "",
        _LLM_NO_PROXY_HOSTS,
    ]
    no_proxy = ",".join(filter(None, no_proxy_parts))
    os.environ["NO_PROXY"] = no_proxy


def _run_migrations() -> None:
    """Run Alembic migrations to head on startup."""
    import logging
    from alembic import command
    from alembic.config import Config
    from pathlib import Path

    log = logging.getLogger("agents_universe.startup")
    alembic_ini = Path(__file__).parent.parent.parent / "alembic.ini"
    if not alembic_ini.exists():
        log.debug("alembic.ini not found at %s, skipping auto-migrate", alembic_ini)
        return
    try:
        cfg = Config(str(alembic_ini))
        cfg.set_main_option("script_location", str(alembic_ini.parent / "alembic"))
        command.upgrade(cfg, "head")
        log.info("Database migrations applied successfully")
    except Exception:
        log.warning("Auto-migration failed; database may need manual upgrade", exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .services.redis_client import init_redis, close_redis
    from agent_core.knowledge.cache import KnowledgeCache
    from agent_core.skills.registry import SkillRegistry
    from agent_core.workflows import WorkflowRegistry

    from .paths import AGENTS_DIR, WORKFLOWS_DIR

    _apply_proxy_settings()
    _run_migrations()

    await init_redis()
    await _sync_agents(str(AGENTS_DIR))

    from .database import AsyncSessionLocal
    from .services.project_deletion import startup_sweep
    async with AsyncSessionLocal() as sweep_db:
        try:
            await startup_sweep(sweep_db)
        except Exception:
            # Cleanup is recoverable; it must never prevent the API from starting.
            import logging
            logging.getLogger("agents_universe.startup").exception("Project deletion sweep failed")

    app.state.knowledge_cache = KnowledgeCache()

    skill_registry = SkillRegistry()
    skill_registry.load_dir(
        str(AGENTS_DIR / "skills"),
        mixin_dir=str(AGENTS_DIR / "skills" / "_mixins"),
    )
    app.state.skill_registry = skill_registry

    workflow_registry = WorkflowRegistry()
    workflow_registry.load_dir(str(WORKFLOWS_DIR))
    app.state.workflow_registry = workflow_registry

    yield
    await close_redis()
    await engine.dispose()


def create_app() -> FastAPI:
    import logging as _logging
    from fastapi import Request
    from fastapi.responses import JSONResponse

    app = FastAPI(
        title="Agents Universe API",
        version="0.1.0",
        root_path=settings.app_root_path,
        lifespan=lifespan,
    )

    _app_log = _logging.getLogger("agents_universe.http")

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        _app_log.error(
            "Unhandled exception on %s %s", request.method, request.url.path, exc_info=exc
        )
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    app.add_middleware(StructuredLoggingMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Auth (public — login/callback/logout don't require a session)
    from .routers.auth import router as auth_router
    app.include_router(auth_router)

    # API routers
    from .routers import agents, api_keys, conversations, integrations, knowledge, media, memories, model_configs, project_secrets, projects, scripts, tier_models, tokens

    app.include_router(agents.router, tags=["agents"])
    app.include_router(projects.router, tags=["projects"])
    app.include_router(conversations.router, tags=["conversations"])
    app.include_router(knowledge.router, tags=["knowledge"])
    app.include_router(tokens.router, prefix="/api/tokens", tags=["tokens"])
    app.include_router(api_keys.router, prefix="/api/api-keys", tags=["api-keys"])
    app.include_router(tier_models.router, prefix="/api/tier-models", tags=["tier-models"])
    app.include_router(model_configs.router, prefix="/api/model-configs", tags=["model-configs"])
    app.include_router(media.router, tags=["media"])
    app.include_router(scripts.router, tags=["scripts"])
    app.include_router(memories.router, tags=["memories"])
    app.include_router(integrations.router, tags=["integrations"])
    app.include_router(project_secrets.router, prefix="/api/projects/{project_id}/secrets", tags=["project-secrets"])

    # WebSocket
    from .websocket import handlers
    app.include_router(handlers.router, tags=["websocket"])

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/ready")
    async def ready():
        return {"status": "ready"}

    # Serve frontend static files if built
    static_dir = Path(__file__).parent.parent.parent / "static"
    if static_dir.exists():
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="frontend")

    return app


app = create_app()
