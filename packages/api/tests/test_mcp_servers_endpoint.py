"""Tests for GET /api/projects/{project_id}/mcp-servers — project MCP
catalog surfaced to the integrations UI (metadata only, never secrets)."""
from __future__ import annotations

from api.paths import PROJECTS_ROOT

CATALOG = """---
slug: integrations/mcp-servers
---
```yaml
servers:
  - slug: github-copilot
    name: GitHub Copilot
    enabled: true
    url: https://mcp.example.com/github
    auth:
      type: bearer
      secret_ref: mcp:github-copilot
      secret_scope: project
  - slug: placeholder
    name: Placeholder
    enabled: false
    url: https://mcp.example.com/placeholder
  - slug: headers-srv
    name: Headers Server
    enabled: true
    url: https://mcp.example.com/headers
    headers:
      X-Team: platform
      Authorization: Bearer should-never-leak
```
"""


async def _write_catalog(project) -> None:
    knowledge = PROJECTS_ROOT / project.slug / "knowledge" / "integrations"
    knowledge.mkdir(parents=True, exist_ok=True)
    (knowledge / "mcp-servers.md").write_text(CATALOG, encoding="utf-8")


async def test_list_mcp_servers_metadata_only(client, make_project):
    project = await make_project()
    await _write_catalog(project)

    resp = await client.get(f"/api/projects/{project.project_id}/mcp-servers")
    assert resp.status_code == 200
    servers = {s["slug"]: s for s in resp.json()}
    assert set(servers) == {"github-copilot", "placeholder", "headers-srv"}

    gh = servers["github-copilot"]
    assert gh["name"] == "GitHub Copilot"
    assert gh["url"] == "https://mcp.example.com/github"
    assert gh["enabled"] is True
    assert gh["auth_type"] == "bearer"
    assert gh["secret_ref"] == "mcp:github-copilot"
    assert gh["has_secret"] is False

    # Disabled servers are listed with their flag so the UI can show them.
    assert servers["placeholder"]["enabled"] is False

    # Sensitive catalog fields must never leave the server.
    raw = resp.text
    assert "should-never-leak" not in raw
    assert "X-Team" not in raw
    assert "Authorization" not in raw


async def test_list_mcp_servers_secret_configured(client, make_project):
    project = await make_project()
    await _write_catalog(project)
    resp = await client.post(
        f"/api/projects/{project.project_id}/secrets",
        json={"service_key": "mcp:github-copilot", "value": "ghp_supersecret"},
    )
    assert resp.status_code == 201

    resp = await client.get(f"/api/projects/{project.project_id}/mcp-servers")
    servers = {s["slug"]: s for s in resp.json()}
    assert servers["github-copilot"]["has_secret"] is True
    assert "ghp_supersecret" not in resp.text


async def test_list_mcp_servers_missing_catalog_empty(client, make_project):
    project = await make_project()
    resp = await client.get(f"/api/projects/{project.project_id}/mcp-servers")
    assert resp.status_code == 200
    assert resp.json() == []
