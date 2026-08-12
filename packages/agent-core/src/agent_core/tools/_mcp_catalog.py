"""MCP server catalog loader - reads project-level MCP server configs from the
``integrations/mcp-servers`` knowledge file.

The catalog is Markdown with one or more YAML fenced blocks, each containing a
``servers`` list (see ``knowledge/_template/mcp-servers.md``).  This module is
the single reader so the catalog acts as the source of truth for MCP server
connection parameters; ``mcp_client.attach_mcp_tools`` consumes the result.

Parsing is deliberately permissive: a malformed block never breaks the whole
catalog, and a missing/unreadable file yields an empty dict.
"""
from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from typing import Any

import frontmatter
import yaml

from .base import ToolContext

_log = logging.getLogger(__name__)

MCP_CATALOG_SLUG = "integrations/mcp-servers"

_YAML_FENCE_RE = re.compile(
    r"^```ya?ml\s*\n(.*?)```", re.DOTALL | re.MULTILINE | re.IGNORECASE
)

_SLUG_SANITIZE_RE = re.compile(r"[^a-z0-9]")


def sanitize_slug(slug: str) -> str:
    """Normalise a server slug into a valid tool-name fragment."""
    return _SLUG_SANITIZE_RE.sub("_", slug.lower()).strip("_")


def load_mcp_servers_from_dir(
    catalog_path: Path, include_disabled: bool = False,
) -> dict[str, dict[str, Any]]:
    """Load and index the MCP server catalog from a specific catalog file.

    Returns ``{sanitized_slug: server_config}``. Disabled servers are
    skipped unless ``include_disabled`` is set (used by the API so the UI
    can show them with their ``enabled`` flag). Missing file, read errors,
    and per-block parse failures are logged and skipped - this function
    never raises and never returns None.

    Kept sync so non-agent callers (e.g. the API) can reuse the exact same
    parser; ``load_mcp_servers`` remains the agent-facing async wrapper.
    """
    if not catalog_path.exists():
        _log.debug("MCP catalog not found at %s", catalog_path)
        return {}

    try:
        content = catalog_path.read_text("utf-8")
    except OSError as exc:
        _log.warning("MCP catalog read failed: %s", exc)
        return {}

    # Strip YAML frontmatter (the file may or may not have one).
    try:
        body = frontmatter.loads(content).content
    except Exception as exc:
        _log.warning("MCP catalog frontmatter parse failed, using raw: %s", exc)
        body = content

    servers: dict[str, dict[str, Any]] = {}
    for match in _YAML_FENCE_RE.finditer(body):
        try:
            block = yaml.safe_load(match.group(1))
        except yaml.YAMLError as exc:
            _log.warning("MCP catalog YAML block skipped: %s", exc)
            continue
        if not isinstance(block, dict):
            continue
        raw_servers = block.get("servers")
        if not isinstance(raw_servers, list):
            continue
        for entry in raw_servers:
            if not isinstance(entry, dict) or not entry.get("slug"):
                _log.debug("MCP server entry without slug skipped: %r", entry)
                continue
            slug = sanitize_slug(str(entry["slug"]))
            if not slug:
                continue
            if slug in servers:
                _log.warning("MCP server slug %r duplicated; later entry overrides", slug)
            servers[slug] = entry

    # Filter disabled servers in-place (unless the caller wants them listed).
    if not include_disabled:
        disabled = [s for s, cfg in servers.items() if not cfg.get("enabled", True)]
        for s in disabled:
            _log.debug("MCP server %r disabled, skipping", s)
            servers.pop(s, None)

    return servers


async def load_mcp_servers(context: ToolContext) -> dict[str, dict[str, Any]]:
    """Load and index the project's MCP server catalog (async wrapper)."""
    catalog_path = Path(context.knowledge_dir()) / "integrations" / "mcp-servers.md"
    return await asyncio.to_thread(load_mcp_servers_from_dir, catalog_path)
