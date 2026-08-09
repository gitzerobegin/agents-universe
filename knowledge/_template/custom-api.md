---
category: integrations
slug: integrations/custom-api
tags: [integration, api, third-party]
title: Custom Third-Party API Integrations
---

# Custom Third-Party API Integrations

This file defines how agents call customer-owned or third-party APIs through the `api_request` tool.

**Security rules:**
- Never store plaintext secrets in this file or any knowledge/memory. Use only `secret_ref` values.
- Secrets are stored in project secrets and resolved server-side by the tool.
- Never pass authentication values in `headers` or `json_body` parameters.

## Integration Catalog

| integration_key | Name | Environments | Auth Type | Secret Ref Pattern | Owner |
|---|---|---|---|---|---|
| (to be filled during project onboarding) | | | | | |

## Integration Template

Copy the block below for each third-party system this project integrates with:

```yaml
integration_key: <unique-key>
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
  type: bearer | api_key_header | basic | cookie | custom_header | none
  secret_ref: third_party:<integration_key>:{environment}
  header_name: X-API-Key  # only for api_key_header / custom_header

defaults:
  timeout_seconds: 30
  max_response_chars: 20000
  require_confirmation_for_write: true

endpoints:
  <endpoint_key>:
    method: GET
    path: /api/v1/<resource>/{resource_id}
    description: <What this endpoint does>
    side_effect: false
    required_params:
      - resource_id
    response_json_path: data
```

`response_json_path` uses plain dot notation (`data`, `data.items`) — the tool does not understand the `$.` JSONPath prefix. Set `side_effect: true` on endpoints that change state; it forces a user confirmation even for GET requests.

## Usage Rules

1. **Use `api_request` for authenticated APIs** — never use `web_fetch` for APIs requiring credentials.
2. **Prefer `endpoint_key`** from the catalog above. The `api_request` tool resolves it **server-side from this file**: the endpoint's method default, path, per-environment base_url, allowed_hosts, response_json_path, and auth defaults are applied automatically. Only use a raw `path` when the catalog does not cover the needed endpoint.
3. **Never pass auth in headers/body** — the tool injects authentication server-side from `secret_ref`.
4. **Missing non-secret config** (base URL, allowed hosts) — ask the user with `user_confirm(kind="text")` and save to project-scoped personal memory via `memory_rw`.
5. **Missing secrets** — let `api_request` handle it; the tool will trigger a secure prompt and save to project secrets automatically.
6. **Write operations** — always confirm with the user before POST/PUT/PATCH/DELETE, especially in production environments.
7. **Response handling** — use `response_json_path` to extract only needed data and keep context window usage minimal.
