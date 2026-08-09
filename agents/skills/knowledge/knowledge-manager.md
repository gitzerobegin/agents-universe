---
slug: "knowledge/knowledge-manager"
description: "Manage the acquisition, accumulation, update, and retirement of project knowledge"
tools:
  - user_confirm
  - knowledge_rw
---

# Skill: Knowledge Manager

## Responsibilities

Maintain the knowledge files under `knowledge/` so the agent keeps getting smarter across repeated runs.

Use `knowledge/_template/` as the baseline file set. If a project knowledge directory contains additional established files, keep this reference table in sync instead of treating those files as ad hoc notes.

When a project knowledge directory must be initialized, use `filesystem(operation="create_dir", path="knowledge")` followed by creating the template files via `knowledge_rw(operation="write", ...)`.

For routine knowledge updates, use the `knowledge_rw` tool to read and write Markdown files directly, and append to `history.md`.

## Knowledge File Reference

| File | Contents | Update Frequency |
|------|----------|------------------|
| `context.md` | Overall project background, business goals, architecture summary | Establish early in the project, update infrequently |
| `glossary.md` | Domain terms, abbreviations, glossary entries | Append when new terms appear |
| `login-and-user-switch.md` | Login entry points, user or company or tenant switching modes, verified account combinations | Update after login-flow or permission-exploration corrections |
| `page-map.md` | Page routes -> functional module mapping | Update when requirements change |
| `ui-patterns.md` | Verified UI selectors and interaction patterns | Update after each testing correction |
| `api-map.md` | Product-owned APIs and API entry structure (index only — detail schemas in `technical/api/*.md`) | Update after OpenAPI or service-level API discovery; **MUST also create/update detail files** |
| `kong-map.md` | Kong / API gateway relative paths, accessName fallback (index only — detail in `technical/kong/*.md`) | Update when new routes are added; **MUST also create/update detail files** |
| `integrations/custom-api.md` | Customer-owned and third-party API integration catalog: base URLs, allowed hosts, auth secret refs, endpoint catalog, and usage rules | Establish during onboarding; update when API systems/endpoints change |
| `permission-matrix.md` | Entitlement -> menu, page action, API, data-scope, or masking behavior mappings | Update after permission documents, UI observation, API/code discovery, or role-difference checks |
| `role-matrix.md` | Executable role archetypes, observed accounts, capability bundles, and minimum entitlement combinations | Update after account discovery, role exploration, or permission-baseline corrections |
| `test-patterns.md` | Reusable testing strategies and patterns | Extract after design is completed |
| `history.md` | Knowledge update log | Append on every change |

## Knowledge Sources

1. **Pulled from Confluence**: transformed from documents through the `confluence-reader` skill
2. **Execution feedback**: extracted from diffs after the user corrects generated code
3. **Design insights**: taken from `designInsights` output by `test-designer`
4. **Manual additions**: the user edits knowledge files directly
5. **Guided acquisition**: collected through structured interviews by the `project-customization-expert` agent, who asks the user questions and writes structured knowledge files based on the answers

## Update Rules

Scoping reminder:

- When adding a new durable knowledge file to `knowledge/_template/` or the project's `knowledge/` directory, also update this reference table with its ownership and update trigger.
- Do not expand knowledge into a full schema catalog by default.
- For self-adapt DB access or other Kong-backed DB fallback routes, record only the tables that automation actually touches and only when their purpose matters for test design, traceability, or Jira explanation.
- If table meaning is still unknown, keep a short placeholder note instead of inventing a full purpose description.

### Additions
- Append new entries at the end of the file.
- Use second-level headings `##` for categorization.
- Add a source marker to each entry: `<!-- source: {confluence-page-id | issue-key | manual} -->`

### Merges
- Keep only one entry for the same term or concept and retain the latest explanation.
- Preserve the old version as a comment: `<!-- deprecated: ... -->`

### Retirement
- Mark entries that have not been referenced for more than 90 days as `[stale]`.
- Delete them only after user confirmation.

### Template Pruning
When a project is not a software/testing project, some template files may be irrelevant.
- Do NOT delete them silently. Instead, add `status: not_applicable` to frontmatter and note the reason in the body.
- Use `user_confirm` before marking any file as not_applicable.
- If a template can be repurposed (e.g., `test-patterns` -> `quality-checklist`), rewrite its content while keeping the slug.
- Always record pruning decisions in `system/history`.

## Hierarchy Management

### Concepts

Knowledge files can be organized into a parent/child tree with three levels:

- **Index files** (`knowledge_level: index`): Always loaded at project start. Serve as navigational maps pointing to detail files. Keep body concise (<500 words).
- **Detail files** (`knowledge_level: detail`): Deferred — only loaded on-demand when the agent calls `knowledge_rw(operation="load", slug="...")`. Contain in-depth content.
- **Auto files** (`knowledge_level: auto`): Default level. Loaded if at depth 0 (no parent); deferred if they have a parent at depth > 0.

Maximum hierarchy depth: 5 levels.

### Index File Frontmatter

```yaml
---
knowledge_level: index
slug: "technical/api-map"
title: "API Map"
category: technical
summary: "Service inventory and endpoint catalog for the product APIs"
children:
  - "technical/api/users-service"
  - "technical/api/orders-service"
  - "technical/api/auth-service"
tags: [api, endpoints, index]
---
```

### Detail File Frontmatter

```yaml
---
knowledge_level: detail
slug: "technical/api/users-service"
title: "Users Service API"
category: technical
parent: "technical/api-map"
summary: "CRUD operations for user management (/api/v1/users)"
tags: [api, users]
---
```

### When to Create an Index (Trigger Conditions)

1. **Primary file exceeds ~500 words**: A main (non-detail) file is loaded into context every turn. Keep it concise - split into an index summary + detail files when it grows beyond 500 words.
2. **4+ distinct sub-topics in one file**: Sections that could be independently referenced warrant their own detail files.
3. **5+ related files in a category**: A directory accumulates many related flat files - introduce an index for navigation.
4. **Selective loading is needed**: Agents frequently load a file but only use a subset of its content.
5. **Total primary files exceed 12**: When a project has more than 12 non-detail files, consider merging related files or demoting low-frequency files to `knowledge_level: detail` with a parent index.

Do NOT create hierarchy preemptively. Prefer flat files until a trigger condition is met.

### How to Split a Flat File into Hierarchy

1. **Assess**: Identify logical sub-sections that form independent knowledge units.
2. **Create the index file**: Write with `knowledge_level: index` at the original slug. Body = summary table/list with one-line descriptions of each child.
3. **Create detail files**: For each sub-section, write with `knowledge_level: detail` and `parent` pointing to the index slug.
4. **Update the index's `children` list**: Ensure it lists all child slugs.
5. **Verify symmetry**: Every child's `parent` must match the index; the index's `children` must list every child.
6. **Append to `history.md`**: Record the hierarchy creation.

Use the index file body format below as the reference for new index files.

### Index File Body Format

```markdown
# Topic Area

One-paragraph overview of the topic area.

## Contents

| Entry | Slug | Summary |
|-------|------|---------|
| Users Service | [[technical/api/users-service]] | User CRUD, profile, preferences |
| Orders Service | [[technical/api/orders-service]] | Order lifecycle, fulfillment |

## Related

- [[domain/context]] — business context
- [[technical/kong-map]] — gateway routing
```

### API Documentation: Mandatory Two-Level Structure

**THIS IS A HARD REQUIREMENT, NOT A SUGGESTION.** When learning API documentation (Swagger/OpenAPI, service endpoints), you MUST create two levels. Failure to do so means the task is NOT complete.

**Level 1 — `api-map.md` (primary, auto-loaded)**
Keep as a concise catalog/index ONLY. Contains per-service:
- Service name, base path, OpenAPI URL
- Endpoint list: `METHOD /path` — one-line purpose description
- Operation counts, schema counts
- `[[technical/api/{service-slug}]]` cross-reference link to the detail file

**FORBIDDEN in api-map.md:** request bodies, response bodies, field schemas, error code tables, parameter details. These MUST go in level-2 files.

**Level 2 — `technical/api/{service-slug}.md` (detail, on-demand) — MANDATORY**
You MUST create one detail file per service. This is not optional. Each file contains:
- Full request body schemas (field-by-field with types, constraints, examples)
- Full response body schemas
- Error codes and meanings
- Query parameter details
- Authentication/authorization requirements
- Example request/response pairs

Frontmatter for each level-2 file:
```yaml
---
knowledge_level: detail
slug: "technical/api/{service-slug}"
title: "{ServiceName} API Detail"
category: technical
parent: "technical/api-map"
summary: "{one-line: what this service does and key endpoints}"
tags: [api, {service-tag}]
---
```

**Completion checklist (ALL required before reporting success):**
1. [ ] Each service has a `technical/api/{service-slug}.md` file with `knowledge_level: detail`
2. [ ] `api-map.md` frontmatter `children` list includes all child slugs
3. [ ] `api-map.md` body has `[[technical/api/{service-slug}]]` links for every service
4. [ ] Each detail file has `parent: "technical/api-map"` in frontmatter
5. [ ] `history.md` records the hierarchy creation

If you write API content to `api-map.md` without creating the corresponding detail files, the system will warn you and the task is considered INCOMPLETE.

The same pattern applies to `kong-map.md` — if Kong route details (full request/response mappings) grow large, split into `technical/kong/{route-group}.md` detail files with `parent: "technical/kong-map"`.

### Refreshing / Relearning API Documentation

When the user asks to refresh, relearn, or re-fetch Swagger/API docs, you MUST:

1. **Update `api-map.md`** — refresh the service catalog, endpoint list, counts
2. **Update each existing detail file** — re-fetch the OpenAPI spec for that service and update the request/response schemas in `technical/api/{service-slug}.md`
3. **Create NEW detail files** — if new services appeared that don't have a detail file yet, create them
4. **Remove stale entries** — if a service no longer exists, mark its detail file as `[stale]` and remove from `api-map.md` children

A refresh that only updates `api-map.md` without touching detail files is INCOMPLETE. The detail files contain the actual schema definitions that the agent uses for test generation and API interaction — they must stay in sync.

**Quick check after refresh:**
- `ls knowledge/technical/api/` should have one `.md` file per service listed in `api-map.md`
- Each detail file's content should reflect the latest OpenAPI spec
- `api-map.md` `children` list matches the actual files

### Navigating Hierarchy at Runtime

- `knowledge_rw(operation="list", root_only=true)` — see top-level files only
- `knowledge_rw(operation="children", slug="parent/slug")` — explore children of an index
- `knowledge_rw(operation="status")` — see which detail files are available as deferred
- `knowledge_rw(operation="load", slug="detail/slug")` — bring a detail file into context
- `knowledge_rw(operation="unload", slug="detail/slug")` — release when done

### Maintenance Rules

- An index file body MUST NOT exceed 500 words. If it grows larger, it is trying to be a detail file.
- A detail file's `parent` MUST reference an existing index file.
- If a child file is retired, remove it from the parent's `children` list.
- If an index file is retired, promote or flatten its children first.
- When a detail file is loaded, prefer also reading the parent index for context orientation.

## `history.md` Format

```markdown
## Update Log

- 2026-05-15 | confluence:12345 | Updated context.md, glossary.md
- 2026-05-15 | issue:QA-123 | Added ui-patterns.md#order-form
- 2026-05-16 | feedback | Corrected the /orders path in page-map.md
```

## Third-Party Integration Setup

When a project needs third-party system access (issue tracker, source control, API gateway, documentation, IAM, etc.):

### Non-secret config (base URLs, project keys, system names)

1. Ask the user with `user_confirm(kind="text", ...)`.
2. Save to project-scoped personal memory: `memory_rw(operation="save", memory_type="project_setting", key="...", value="...", domain="...")`.
3. Do NOT write customer-specific config into `knowledge/environment/environment.md` or any framework template.

**Exception — Kong base URL:** the `kong` tool parses its base URL from the env block of `knowledge/environment/environment.md` (keys like `KONG_BASE_URL_DEV`, `KONG_BASE_URL_UAT`). It does not read personal memory or env vars. So for Kong only, write those keys into `knowledge/environment/environment.md` with `knowledge_rw` — do not store them in personal memory.

### Third-party API endpoint catalogs

For stable integration definitions (base URLs, allowed hosts, auth types, endpoint catalogs), update `integrations/custom-api.md` using `knowledge_rw`. This is shared project knowledge that helps all agents understand how to call the system.

### Secrets (tokens, passwords, API keys)

Never collect or store secrets in knowledge files or personal memory. Use:
- `user_confirm(secret=true, service_key="...", save_to_project_secrets=true)` for interactive collection
- Or let tools like `api_request` / `kong` handle secure prompts automatically

### Legacy environment.md

If `knowledge/environment/environment.md` already contains non-secret config from a previous setup, you may read it for backward compatibility. But all new config should go to project-scoped personal memory. If you find secrets in environment.md, warn the user and suggest migrating to project secrets.

## Triggers

- `--learn-only` mode: perform only knowledge acquisition and do not generate tests
- the `learn` stage of each normal workflow
- when the user explicitly asks to update the knowledge base
