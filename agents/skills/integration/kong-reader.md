---
slug: "integration/kong-reader"
description: "Call Kong / OpenAPI endpoints based on the project base and kong-map knowledge, automatically resolve the Kong key from user tokens by environment, and send it in the x-api-key header"
---

# Skill: Kong Reader

## Trigger Conditions

- The user asks to inspect a project's Kong / OpenAPI / api-docs.
- The user asks to build an endpoint path from the project base.
- The user provides one or more full Kong URLs and expects the agent to read or reuse them directly.
- The current task needs to supplement the project's API-doc entry point, service catalog, or live response examples.

## Required Knowledge

Read these knowledge files first:

1. `knowledge/kong-map.md`
2. `knowledge/login-and-user-switch.md`

If the project files do not exist, fall back to:

1. `knowledge/_template/kong-map.md`
2. `knowledge/_template/login-and-user-switch.md`

## Execution Steps

1. If the user provides a full Kong URL, normalize it immediately into:
	- project base
	- relative path
	- environment hint
	Do not ask the user to rewrite it as a relative path first.
2. If the user provides multiple full Kong URLs that represent variants such as AFC / LC, treat them as candidate route variants for the same Kong-backed capability unless evidence shows they are unrelated.
3. Resolve the project base with this priority: user-specified `--base` > normalized base from the provided URL > `KONG_BASE_URL_{ENV}` in `environment/environment` knowledge config block.
4. Access the target endpoint with the `kong` tool:

```json
kong(operation="request", path="<relative-path>", method="GET", env="dev")
kong(operation="request", path="<relative-path>", method="POST", body={...}, env="uat")
```

The `kong` tool automatically resolves the base URL from `KONG_BASE_URL_{ENV}` in the project's `environment/environment` config block (e.g. `KONG_BASE_URL_DEV`, `KONG_BASE_URL_UAT`, `KONG_BASE_URL_INT`). Only pass `base_url` explicitly if overriding the project configuration.

5. If the endpoint is not `GET`, set `method` and include `body` as a JSON object.
6. The tool automatically selects the token based on environment: `env="dev"` uses `kong:dev`, `env="uat"` uses `kong:uat`, `env="int"` uses `kong:int`.
7. If the target endpoint also depends on business login state or company / tenant switching, establish that business context according to `login-and-user-switch.md`.
8. If the provided URLs expose route variants such as `/kong/api/variant-a/tables` and `/kong/api/variant-b/tables`, write both into `kong-map.md` as route variants and record the observed difference instead of collapsing them into one guessed path.

## Output Requirements

- Prefer structured JSON or structured Markdown.
- Record at least: request URL, method, status code, and key response fields.
- When the input started as full Kong URLs, record the normalized relative paths back into `kong-map.md` so later runs can reuse them without the full host.
- If the Kong endpoint maps to a downstream business endpoint, record that mapping as well when supplementing knowledge, for example the corresponding `POST /closed-contracts`.
- If Kong is a gateway layer, distinguish between the gateway request body and the downstream business-interface request body; do not assume the downstream DTO can be used directly as the Kong body.
- If the result is being used to supplement knowledge, write back to `kong-map.md` or `history.md`, and do not write the token into knowledge.

## Error Handling

- Missing token for the target environment: the `kong` tool will automatically prompt the user via a secure input dialog to provide the token. The token is encrypted and saved as a project secret (`kong:{env}`) — it never passes through the LLM. Any project member with access can subsequently use this token via the tool.
- Missing Kong base URL: tell the user to set `KONG_BASE_URL_DEV` / `KONG_BASE_URL_UAT` / `KONG_BASE_URL_INT` in the project's `environment/environment` config block.
- Non-2xx response: preserve the original `status` and `body`; do not guess at the meaning.
- Incorrect base/path concatenation: first check whether the relative path in knowledge starts with `/`, then check the Kong Gateway table in environment knowledge.

## Credentials

```yaml
credentials:
  - service_key: kong:dev
    environment: dev
    scope: project
    required: true
    description: Kong Dev API token (stored as project secret)
  - service_key: kong:uat
    environment: uat
    scope: project
    required: false
    description: Kong UAT API token (stored as project secret)
  - service_key: kong:int
    environment: int
    scope: project
    required: false
    description: Kong INT API token (stored as project secret)
```

Tokens are managed via the Memory tab → 项目密钥 panel, or interactively when first needed.
