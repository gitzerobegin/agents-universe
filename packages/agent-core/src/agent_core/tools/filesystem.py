"""Filesystem tool — read/write/list files within the project scope."""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any

from .base import Tool, ToolContext

_log = logging.getLogger(__name__)


def _normalize_rel_path(rel_path: str, project_fs_path: str) -> str:
    """Strip erroneous absolute or project-prefixed paths to workspace-relative form.

    Models sometimes output paths like:
      - /app/projects/slug/tests/...  (container absolute)
      - projects/slug/tests/...       (repo-relative with project prefix)
      - slug/tests/...                (bare slug prefix)
    All should resolve to just: tests/...
    """
    base = Path(project_fs_path).resolve()
    slug = base.name

    normalized = rel_path.replace("\\", "/")

    # Strip absolute path prefix matching the workspace (resolved or raw form)
    for prefix in (
        str(base).replace("\\", "/") + "/",
        project_fs_path.replace("\\", "/").rstrip("/") + "/",
    ):
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix):]
            return normalized or rel_path
        stripped = normalized.lstrip("/")
        prefix_no_slash = prefix.lstrip("/")
        if stripped.startswith(prefix_no_slash):
            normalized = stripped[len(prefix_no_slash):]
            return normalized or rel_path

    normalized = normalized.lstrip("/")

    # Strip "projects/slug/" prefix
    prefix_pattern = re.compile(rf"^projects/{re.escape(slug)}/", re.IGNORECASE)
    normalized = prefix_pattern.sub("", normalized)

    # Strip bare "slug/" prefix (only if it matches the current project slug)
    if normalized.startswith(f"{slug}/"):
        normalized = normalized[len(slug) + 1:]

    return normalized or rel_path


def _read_file(target: Path, rel_path: str) -> dict[str, Any]:
    try:
        content = target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        _log.warning("filesystem read_file: not UTF-8: %s", rel_path)
        return {"error": f"Cannot read {rel_path}: file is not valid UTF-8 (binary?)"}
    except PermissionError:
        _log.warning("filesystem read_file: permission denied: %s", rel_path)
        return {"error": f"Permission denied: {rel_path}"}
    except OSError as e:
        _log.warning("filesystem read_file: OSError on %s: %s", rel_path, e)
        return {"error": f"Cannot read {rel_path}: {e}"}
    return {"content": content, "path": rel_path, "size_bytes": len(content.encode())}


def _list_dir(target: Path, rel_path: str) -> dict[str, Any]:
    if not target.exists():
        return {"error": f"Directory not found: {rel_path}"}
    if not target.is_dir():
        return {"error": f"Not a directory: {rel_path}"}
    entries = []
    for entry in sorted(target.iterdir()):
        entries.append({
            "name": entry.name,
            "type": "dir" if entry.is_dir() else "file",
            "size_bytes": entry.stat().st_size if entry.is_file() else 0,
        })
    return {"entries": entries, "count": len(entries)}


class FilesystemTool(Tool):
    name = "filesystem"
    description = (
        "Read, write, list, or delete files within the current project directory. "
        "All paths must be relative to the project root or knowledge directory."
    )
    parameters = {
        "type": "object",
        "properties": {
            "operation": {
                "type": "string",
                "enum": ["read_file", "write_file", "list_dir", "delete_file", "create_dir"],
                "description": "The filesystem operation to perform",
            },
            "path": {
                "type": "string",
                "description": "Relative path from the project root",
            },
            "content": {
                "type": "string",
                "description": "Content to write (for write_file only)",
            },
        },
        "required": ["operation", "path"],
    }

    async def execute(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        operation = params["operation"]
        rel_path = _normalize_rel_path(params["path"], context.project_fs_path)

        # Framework dirs (agents/, workflows/, knowledge/_template/) are read
        # from the framework root. agents/ and workflows/ are overlay paths:
        # the project workspace shadows the global copies — reads prefer the
        # workspace, writes are routed to the workspace. knowledge/_template
        # stays strictly read-only.
        _is_framework_path = (
            rel_path.startswith("agents/")
            or rel_path.startswith("workflows/")
            or rel_path == "knowledge/_template"
            or rel_path.startswith("knowledge/_template/")
        )
        if _is_framework_path and context.framework_root:
            _is_shadowed = rel_path.startswith("agents/") or rel_path.startswith("workflows/")
            if operation in ("write_file", "delete_file", "create_dir"):
                # Shadowed writes fall through to the project-scope handling
                # below (they belong to the workspace, never the framework).
                if not _is_shadowed:
                    return {"error": f"{rel_path.split('/')[0]}/ directory is read-only"}
            else:
                if _is_shadowed:
                    # Reads prefer the project workspace copy when present.
                    ws_base = Path(context.project_fs_path).resolve()
                    ws_target = (ws_base / rel_path).resolve()
                    if ws_target.is_relative_to(ws_base) and ws_target.exists():
                        if operation == "list_dir":
                            return _list_dir(ws_target, rel_path)
                        return _read_file(ws_target, rel_path)
                if operation not in ("read_file", "list_dir"):
                    return {"error": f"{rel_path.split('/')[0]}/ directory is read-only"}
                target = (Path(context.framework_root) / rel_path).resolve()
                fw_root = Path(context.framework_root).resolve()
                if not target.is_relative_to(fw_root):
                    return {"error": f"Access denied: path {rel_path!r} is outside allowed scope"}
                if not target.exists():
                    if operation == "list_dir":
                        return {"error": f"Directory not found: {rel_path}"}
                    parent = target.parent
                    hint: dict[str, Any] = {"error": f"File not found: {rel_path}"}
                    if parent.is_dir():
                        hint["available_in_parent"] = sorted(e.name for e in parent.iterdir())[:30]
                    return hint
                if operation == "list_dir":
                    return _list_dir(target, rel_path)
                return _read_file(target, rel_path)

        # Security: resolve and validate path is within project scope
        base = Path(context.project_fs_path).resolve()
        target = (base / rel_path).resolve()
        if not target.is_relative_to(base):
            return {"error": f"Access denied: path {rel_path!r} is outside project scope"}

        if operation == "read_file":
            if not target.exists():
                parent = target.parent
                hint: dict[str, Any] = {"error": f"File not found: {rel_path}"}
                if parent.is_dir():
                    names = sorted(e.name for e in parent.iterdir())
                    hint["available_in_parent"] = names[:30]
                return hint
            return _read_file(target, rel_path)

        elif operation == "write_file":
            content = params.get("content", "")
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                target.write_text(content, encoding="utf-8")
            except PermissionError:
                _log.warning("filesystem write_file: permission denied: %s", rel_path)
                return {"error": f"Permission denied: {rel_path}"}
            except OSError as e:
                _log.warning("filesystem write_file: OSError on %s: %s", rel_path, e)
                return {"error": f"Cannot write {rel_path}: {e}"}
            return {"success": True, "path": rel_path, "bytes_written": len(content.encode())}

        elif operation == "list_dir":
            return _list_dir(target, rel_path)

        elif operation == "delete_file":
            if not target.exists():
                return {"error": f"File not found: {rel_path}"}
            target.unlink()
            return {"success": True, "deleted": rel_path}

        elif operation == "create_dir":
            target.mkdir(parents=True, exist_ok=True)
            return {"success": True, "path": rel_path}

        return {"error": f"Unknown operation: {operation}"}
