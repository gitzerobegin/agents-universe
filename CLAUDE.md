# Agents Universe — Enterprise AI Agent Framework

## Project Overview

Full-stack enterprise AI agent framework that runs in Linux containers. Agents have autonomous planning capabilities, multi-LLM support with three complexity tiers, on-demand knowledge loading, and a Codex-style web UI.

**Core principle:** Project knowledge is loaded in full when a project is selected. No embedding model — context management is through MD file cross-references (`[[slug]]`).

## Monorepo Layout

| Directory | Purpose |
|---|---|
| `packages/agent-core/` | Python 3.12 — LLM orchestration engine (pure library, no HTTP) |
| `packages/api/` | Python 3.12 — FastAPI web service, auth, DB, WebSocket |
| `packages/web/` | TypeScript + React 18 — Codex-style browser UI |
| `agents/` | Agent definitions (`*.agent.md`) and skills (`skills/**/*.md`) |
| `knowledge/` | Global framework knowledge base (system/, technical/, _template/) |
| `workflows/` | Workflow definitions (`*.workflow.md`) — agent reads and follows |

## Development Commands

```bash
# API (from packages/api/)
PYTHONPATH=src python -m uvicorn api.main:app --port 8000

# Frontend (from packages/web/)
npm run dev

# Run knowledge indexer for a project
python -m agent_core.knowledge.index --project {slug}

# DB migrations (from packages/api/)
alembic upgrade head
alembic revision --autogenerate -m "description"

# Docker local stack
docker compose up
docker compose up --build
```

## Key Conventions

1. **Token security** — Encrypted tokens are never logged, printed, or included in error messages. AES-256-GCM in `token_vault.py`.
2. **Knowledge cross-links** — Use `[[slug]]` syntax inside Markdown files. Resolved to `knowledge_id` at index time.
3. **Project context loading** — `knowledge/loader.py` loads all project knowledge files on project selection. If budget exceeded, overflow files listed for Agent to read via `knowledge_rw` tool.
4. **DB primary keys** — Always `UNIQUEIDENTIFIER DEFAULT NEWID()`. Never use `IDENTITY`.
5. **SQL Server driver** — Use `mssql+aioodbc`. Never use `pymssql`.
6. **Project isolation** — Knowledge queries always scope to `project_id = :current OR project_id IS NULL`. No cross-project queries.
7. **Agent definitions** — Markdown frontmatter + body in `agents/*.agent.md`. Three model tiers: `model_low`, `model_mid`, `model_high`.
8. **Skill types** — `guidance` (LLM instructions), `template` (code templates), `executable` (runnable code blocks), `composite` (chains other skills).
9. **Workflow definitions** — Same format as skills. Files end in `.workflow.md`. No YAML engine — the agent reads and executes.
10. **Image outputs** — Stored in `{PROJECTS_ROOT}/{slug}/.tmp/media/{conversation_id}/`. Served via `/api/media/` endpoint with JWT auth. Never stored as DB blobs.

## Sub-project Workspace Structure

`PROJECTS_ROOT` is a **required** env var pointing to an external directory (outside the repo). Each sub-project created via `POST /api/projects` gets an isolated workspace:

```
{PROJECTS_ROOT}/
└── {slug}/
    ├── knowledge/      ← initialized from knowledge/_template/
    ├── tests/          ← QA agent generates test scripts here
    └── .tmp/
        ├── media/{conversation_id}/   ← screenshots and generated images
        └── work/                      ← temporary working files
```

## Architecture Decisions

- **Python for agent-core + API**: Richer AI/ML ecosystem (all LLM SDKs).
- **No embedding model**: Knowledge is loaded in full per project. No vector search, no sentence-transformers dependency.
- **CodeMirror 6 in Composer**: Multi-line Markdown input with `@mention` and `/command` support.
- **Completeness score is denormalized**: Stored in `knowledge_metadata` to avoid recomputation on every read.
- **Redis for session + active users**: OAuth session keyed `session:{session_id}` (TTL=24h), active users tracked via sorted set.
- **Agentic Loop**: `plan_task` tool triggers structured task planning; tasks tracked in `agent_tasks` DB table.

## Files Never to Commit

- `.env` — all secrets
- `.claude/settings.local.json`
- Any files under `PROJECTS_ROOT` — sub-project workspaces are user data, not application code

## Model Routing

- 分析代码或编写代码时，通过 Agent 工具指定 `model: "opus"` 或切换到 Opus 子代理执行

## Testing Strategy

- `agent-core`: pytest + pytest-asyncio. Mock LLM providers via recorded VCR cassettes.
- `api`: pytest + httpx AsyncClient. Test DB uses SQLite in-memory (SQLAlchemy 2.x is dialect-agnostic for most queries).
- `web`: Vitest + React Testing Library.
