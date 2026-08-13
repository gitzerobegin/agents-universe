"""Tests for the MCP server catalog loader (_mcp_catalog)."""
from __future__ import annotations

import pytest

from agent_core.tools._mcp_catalog import load_mcp_servers, sanitize_slug
from agent_core.tools.base import ToolContext

import tempfile


def _make_context(fs_path: str) -> ToolContext:
    return ToolContext(
        project_id="p1",
        project_fs_path=fs_path,
        conversation_id="c1",
        user_id="u1",
    )


def _write_catalog(fs_path: str, content: str) -> None:
    import os

    integrations_dir = os.path.join(fs_path, "knowledge", "integrations")
    os.makedirs(integrations_dir, exist_ok=True)
    with open(os.path.join(integrations_dir, "mcp-servers.md"), "w", encoding="utf-8") as f:
        f.write(content)


# ---------------------------------------------------------------------------
# sanitize_slug
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("github-copilot", "github_copilot"),
        ("My Server!", "my_server"),
        ("foo.bar", "foo_bar"),
        ("UPPER", "upper"),
        ("---leading-trailing---", "leading_trailing"),
    ],
)
def test_sanitize_slug(raw: str, expected: str) -> None:
    assert sanitize_slug(raw) == expected


# ---------------------------------------------------------------------------
# load_mcp_servers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_load_missing_file_returns_empty():
    with tempfile.TemporaryDirectory() as tmp:
        ctx = _make_context(tmp)
        result = await load_mcp_servers(ctx)
        assert result == {}


@pytest.mark.asyncio
async def test_load_single_server():
    with tempfile.TemporaryDirectory() as tmp:
        _write_catalog(tmp, """\
---
category: integrations
slug: integrations/mcp-servers
---

# MCP Servers

```yaml
servers:
  - slug: github-copilot
    name: GitHub MCP
    enabled: true
    transport: streamable_http
    url: https://mcp.example.com/mcp
    auth:
      type: bearer
      secret_ref: mcp:github-copilot
      secret_scope: project
```
""")
        ctx = _make_context(tmp)
        result = await load_mcp_servers(ctx)
        assert "github_copilot" in result
        cfg = result["github_copilot"]
        assert cfg["name"] == "GitHub MCP"
        assert cfg["url"] == "https://mcp.example.com/mcp"
        assert cfg["auth"]["secret_ref"] == "mcp:github-copilot"


@pytest.mark.asyncio
async def test_load_slug_sanitization():
    with tempfile.TemporaryDirectory() as tmp:
        _write_catalog(tmp, """\
```yaml
servers:
  - slug: My-Server.Name
    name: Test
    url: https://mcp.example.com
```
""")
        ctx = _make_context(tmp)
        result = await load_mcp_servers(ctx)
        assert "my_server_name" in result
        assert "My-Server.Name" not in result


@pytest.mark.asyncio
async def test_load_disabled_filtered():
    with tempfile.TemporaryDirectory() as tmp:
        _write_catalog(tmp, """\
```yaml
servers:
  - slug: active
    name: Active
    url: https://active.example.com
  - slug: inactive
    name: Inactive
    url: https://inactive.example.com
    enabled: false
```
""")
        ctx = _make_context(tmp)
        result = await load_mcp_servers(ctx)
        assert "active" in result
        assert "inactive" not in result


@pytest.mark.asyncio
async def test_load_multiple_blocks_merged():
    with tempfile.TemporaryDirectory() as tmp:
        _write_catalog(tmp, """\
```yaml
servers:
  - slug: server-a
    name: Server A
    url: https://a.example.com
```

```yaml
servers:
  - slug: server-b
    name: Server B
    url: https://b.example.com
```
""")
        ctx = _make_context(tmp)
        result = await load_mcp_servers(ctx)
        assert set(result.keys()) == {"server_a", "server_b"}


@pytest.mark.asyncio
async def test_load_duplicate_slug_overrides():
    with tempfile.TemporaryDirectory() as tmp:
        _write_catalog(tmp, """\
```yaml
servers:
  - slug: dup
    name: First
    url: https://first.example.com
  - slug: dup
    name: Second
    url: https://second.example.com
```
""")
        ctx = _make_context(tmp)
        result = await load_mcp_servers(ctx)
        assert len(result) == 1
        assert result["dup"]["name"] == "Second"


@pytest.mark.asyncio
async def test_load_bad_yaml_block_skipped():
    with tempfile.TemporaryDirectory() as tmp:
        _write_catalog(tmp, """\
```yaml
servers:
  - slug: good
    name: Good
    url: https://good.example.com
```

```yaml
:::not valid yaml:::
```
""")
        ctx = _make_context(tmp)
        result = await load_mcp_servers(ctx)
        assert "good" in result
        assert len(result) == 1


@pytest.mark.asyncio
async def test_load_entry_without_slug_skipped():
    with tempfile.TemporaryDirectory() as tmp:
        _write_catalog(tmp, """\
```yaml
servers:
  - slug: has-slug
    name: Has Slug
    url: https://has.example.com
  - name: No Slug
    url: https://noslug.example.com
```
""")
        ctx = _make_context(tmp)
        result = await load_mcp_servers(ctx)
        assert "has_slug" in result
        assert len(result) == 1
