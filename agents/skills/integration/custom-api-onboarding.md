---
slug: "integration/custom-api-onboarding"
description: "End-to-end onboarding of a NEW third-party REST system into the project's integrations/custom-api catalog: collect config, capture secrets securely, write the catalog entry, verify with api_request, and optionally import an OpenAPI/Swagger spec"
type: "guidance"
triggers:
  - "新系统接入"
  - "接入新系统"
  - "新增集成"
  - "onboard"
  - "导入 openapi"
  - "导入 swagger"
tools:
  - api_request
  - knowledge_rw
  - user_confirm
  - secret_vault
  - memory_rw
  - web_fetch
  - filesystem
---

# Skill: Custom API Onboarding

## When to Use

- The user asks to integrate a **new** third-party system (new `integration_key`).
- The catalog (`integrations/custom-api`) has no entry for the system.
- The user asks to import an OpenAPI / Swagger spec into the project.
- A consumer failed with "endpoint not found in catalog" and the gap needs onboarding.

**NOT for** calling an existing catalog entry — use `integration/custom-api-consumer` instead.

## First Reads (always, in order)

1. `knowledge_rw(operation="list", category="integrations")` — see what exists.
2. `knowledge_rw(operation="read", slug="integrations/custom-api")` — read the current catalog to avoid duplicate `integration_key`s and to preserve existing entries when rewriting.
3. `secret_vault(operation="list")` — see which user-scope keys already exist.

## Catalog Entry Format

Every integration is one YAML fenced block appended to `integrations/custom-api.md`:

```yaml
integration_key: <unique-kebab-case-key>
display_name: <Human-readable name>
environments:
  dev:
    base_url: https://<service>-dev.example.com
    allowed_hosts:
      - <service>-dev.example.com
  uat:
    base_url: https://<service>-uat.example.com
    allowed_hosts:
      - <service>-uat.example.com
auth:
  type: bearer | api_key_header | basic | cookie | custom_header | body_field | none
  secret_ref: third_party:<integration_key>:{environment}
  header_name: X-API-Key  # only for api_key_header / custom_header
defaults:
  timeout_seconds: 30
  max_response_chars: 20000
endpoints:
  <endpoint_key>:
    method: GET
    path: /api/v1/<resource>/{resource_id}
    description: <What this endpoint does>
    side_effect: false   # true = write/state-changing; forces user confirmation even for GET
    response_json_path: <dot-notation, e.g. data.items — NOT $.data>
```

Rules: `endpoint_key` is short kebab-case; `response_json_path` uses plain dot notation (`data.items`, never `$.data`); endpoints with side effects (POST/PUT/PATCH/DELETE or state changes) MUST set `side_effect: true`; `{environment}` in `secret_ref` is substituted server-side with the selected environment.

## Step 1 — Collect Non-Secret Config

Collect per-environment base URLs, allowed hosts, and auth type one field at a time with `user_confirm` (keep it conversational, one question per turn):

```
user_confirm(
  kind="text",
  question="What is the DEV base URL for the <name> API?",
  field_key="<ik>:dev:base_url"
)
```

Missing non-secret config is collected this way and may also be saved as a project-scoped personal memory (`memory_rw(operation="save", memory_type="project_setting", ...)`) so future sessions do not re-ask.

## Step 2 — Capture Secrets (Never Plaintext in Chat)

Secrets are captured ONLY through secure prompts — plaintext never reaches the LLM or the conversation history.

- **Project scope** (default for custom integrations):

```
user_confirm(
  question="API token required for <name> (DEV environment)",
  secret=true,
  service_key="third_party:<integration_key>:dev",
  environment="dev",
  save_to_project_secrets=true
)
```

- **User vault scope** (personal credentials): `secret_vault(operation="save", service_key="<key>", display_name="<name>")`.

Never echo the value, never write it into knowledge/memory/chat. If the user pastes a token into a normal text message, ask them to enter it through the secure dialog instead and do NOT repeat the value back.

## Step 3 — Write the Catalog Entry

1. Build the full file content: preserve all existing entries and append the new YAML block.
2. Update the integration summary table at the top of the file with a row for the new entry.
3. Write with `knowledge_rw` (full-file rewrite, triggers reindex automatically):

```
knowledge_rw(
  operation="write",
  slug="integrations/custom-api",
  content=<full file content>,
  change_summary="Add integration <integration_key>"
)
```

## Step 4 — Verify Connectivity

Call the cheapest endpoint with `response_mode="status"`:

```
api_request(
  integration_key="<integration_key>",
  endpoint_key="<cheapest-endpoint>",
  method="GET",
  response_mode="status",
  environment="dev"
)
```

- 2xx → mark the entry `verified: true` (add `verified: true` + date to the YAML block and rewrite).
- Non-2xx → keep `verified: false`, record the observed error next to the entry, and troubleshoot (see the consumer skill's failure table).
- The tool auto-prompts for missing secrets via a secure dialog — do not ask the user for plaintext tokens.

## Step 5 — Report

Summarize: `integration_key`, environments, endpoints, **verified vs inferred**, secret storage location (scope), and next steps. Never include secret values.

## Optional: OpenAPI / Swagger Import

1. **Get the spec**: public specs via `web_fetch(url=..., max_chars=50000)`. Private/authenticated specs: ask the user to upload the file, then read it with `filesystem` — never stash credentials in `web_fetch`.
2. **Convert `paths` → catalog endpoints**: each path+operation becomes an endpoint (method, path, description, `required_params` from parameters; the first response-schema key is a `response_json_path` hint only — do not assert it until verified).
3. **Import as `verified: false`** — imported specs are unverified by definition.
4. **Write detail knowledge per the knowledge-ingestion conventions**: create `technical/api/{service-slug}.md` with `knowledge_level: detail` and `parent: "technical/api/api-map"`, update `api-map.md` frontmatter `children` + body cross-references `[[technical/api/{service-slug}]]`.

## Failure Handling

- Catalog write rejected (invalid slug/format): fix and retry.
- Connectivity 404/405 → wrong environment base_url in the entry; fix and re-verify.
- 401/403 → wrong secret_ref scope or environment tag; re-capture the secret for the right env.
- Host blocked by URL-safety check → `allowed_hosts` missing for that environment; fix the entry.
- Same root cause failing 2+ times → stop and ask the user; never fabricate endpoints or response fields.
