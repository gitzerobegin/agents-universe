---
slug: "integration/self-adapt-db-access"
description: "Use and register the self-adapt DB access service as the last fallback test data source through existing Kong routes, and highlight those Jira steps in red"
---

# Skill: Self-Adapt DB Access Service

Ensure `workflows/test-artifact-and-jira-conventions.workflow.md` is loaded. If the current task is a Jira test workflow, ensure `workflows/automation-workflow-playbook.workflow.md` is also loaded.

## Trigger Conditions

- The user provides or confirms a Kong path such as `/kong/api/{accessName}/tables`.
- The user provides full variant URLs such as `https://.../kong/api/<variant-a>/tables` and `https://.../kong/api/<variant-b>/tables`.
- The current story has no stable UI entry and no stable system-owned API for the target assertion.
- The user explicitly asks to use the self-adapt DB access service.

## What This Service Is

As documented in project knowledge:

- It is a Spring Boot service that scans configured datasources and exposes dynamic CRUD APIs.
- It supports multiple named datasources.
- The access-name-aware surface is `/api/{accessName}/...`.
- Table discovery is `GET /api/{accessName}/tables`.
- Datasource discovery is `GET /api/datasources`.
- Dynamic CRUD examples include `GET /api/{accessName}/{tableName}` and `GET /api/{accessName}/{tableName}/{id}`.
- In the current gateway usage, consume it through the existing Kong path.
- Discovery routes such as `GET /kong/api/<variant-a>/tables` and `GET /kong/api/<variant-b>/tables` only reveal which tables have generated APIs; after discovery, register every returned table's generated CRUD routes in `kong-map.md`.

## Source Priority Rule

When choosing a verification path, always use this order:

1. UI or UI+integration when the behavior is stably observable through the product.
2. The system's own business API when there is no reliable UI path.
3. The self-adapt DB access service only when both UI and system-owned API are unavailable or insufficient.

Do not jump to the self-adapt DB access service just because it is convenient.

## Kong Route Rule

Use the `kong` tool to fetch discovery results (use the actual paths configured in your project's `kong-map.md`):

```json
kong(operation="request", path="/kong/api/<variant-a>/tables", method="GET")
kong(operation="request", path="/kong/api/<variant-b>/tables", method="GET")
```

The `kong` tool handles authentication automatically. Do not open, search, quote, print, or summarize credential values.

Then use the returned table lists to register dynamic CRUD routes by calling Kong for each table:

For each returned table, register these dynamic Kong routes:

- `GET /kong/api/{accessName}/{tableName}`
- `GET /kong/api/{accessName}/{tableName}/{id}`
- `POST /kong/api/{accessName}/{tableName}`
- `PUT /kong/api/{accessName}/{tableName}/{id}`
- `DELETE /kong/api/{accessName}/{tableName}/{id}`

If the user provides full Kong URLs instead of relative paths, the agent should automatically:

1. Normalize them into project base + relative path.
2. Write the normalized variants into `kong-map.md`.
3. Reuse those normalized entries through the `kong` tool: `kong(operation="request", path="...", method="GET", env="dev")`.

Do not ask the user to manually convert the URLs into `kong-map` format first.

## Variant Rule

If the target story may differ between named variants (e.g. `<variant-a>` and `<variant-b>`), do not assume the Kong path always encodes that difference through `accessName`.

Preferred order:

1. Use the real gateway path or full URL first as configured in project knowledge (`kong-map.md`).
2. Check whether the variant distinction is carried by path, params, headers, returned table set, or downstream business meaning.
3. Record only the actually observed distinction. Keep concrete route variants in `kong-map.md` when the live route exposes them.
4. When the live route does not expose variant segments, do not fabricate them.

When a user provides two concrete variants explicitly, prefer the user's evidence over older knowledge.

The actual variant names (`<variant-a>`, `<variant-b>`) are project-specific — read them from the project's `kong-map.md` or environment knowledge, not from a hardcoded list.

## Jira Marking Rule

If a test design, Jira test-card description, or execution writeback uses the self-adapt DB access service, the affected steps must be marked in red.

Use this source marker in bodies that will be sent through the framework CLI:

```text
[SELF-ADAPT-DB] Query /kong/api/tables through Kong because no stable UI or product API is available.
```

Framework behavior:

- `jira(operation="create_test_issue", ...)`
- `jira(operation="update_description", ...)`
- `jira(operation="add_comment", ...)`
- `jira(operation="create_test_cycle", ...)`

All convert lines prefixed with `[SELF-ADAPT-DB]` or `[DB-SERVICE]` into Jira red text automatically.

## Output Requirements

- Whenever this service is used, explicitly state why UI and product API were insufficient.
- Record the concrete gateway path and table name.
- Record the table purpose when it is known, for example the business meaning of the table or why it is the right fallback source.
- If variant differences were relevant, record the actual distinguishing factor, not an assumed `accessName`.
- If the user provided full variant URLs, persist both normalized route variants into `kong-map.md` automatically.
- Write Kong-backed fallback route knowledge into `kong-map.md`, not `api-map.md`.
- Do not stop after registering only `.../tables`; those are discovery routes, not the full generated API surface.
- Only write to `api-map.md` when the same business fact also needs a separate product-owned API inventory entry.
- Do not write secrets such as Kong Admin tokens or gateway keys into knowledge or Jira.
