"""SQL query tool — read-only queries + special server operations."""
from __future__ import annotations

import logging
import re
from typing import Any

from .base import Tool, ToolContext

_log = logging.getLogger(__name__)

# Special operations that are not raw SQL
_SPECIAL_OPS = {"reindex_knowledge"}

# Keywords that must never appear in a read-only query (word-boundary match)
_FORBIDDEN_KEYWORDS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|MERGE|GRANT|REVOKE|EXEC|EXECUTE|INTO|OPENROWSET|OPENQUERY|xp_\w+|sp_\w+)\b",
    re.IGNORECASE,
)
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT_RE = re.compile(r"--[^\n]*")

# Tables that contain encrypted credentials or sensitive user data.
# Queries referencing these are blocked to prevent token/secret exfiltration.
_BLOCKED_TABLES = re.compile(
    r"\b(user_tokens|user_api_keys|project_secrets|personal_memories)\b",
    re.IGNORECASE,
)


def _validate_readonly_select(query: str) -> str | None:
    """Return an error message if the query is not a single read-only SELECT."""
    # Strip comments so keywords can't hide inside them
    stripped = _BLOCK_COMMENT_RE.sub(" ", query)
    stripped = _LINE_COMMENT_RE.sub(" ", stripped).strip()
    if not stripped:
        return "Empty query"
    if not stripped.upper().startswith(("SELECT", "WITH")):
        return "Only SELECT queries are allowed. Use 'operation' for server operations."
    # Reject statement batching: no semicolons except one optional trailing
    if ";" in stripped.rstrip().rstrip(";"):
        return "Multiple SQL statements are not allowed."
    match = _FORBIDDEN_KEYWORDS.search(stripped)
    if match:
        return f"Forbidden keyword in read-only query: {match.group(0)}"
    table_match = _BLOCKED_TABLES.search(stripped)
    if table_match:
        return f"Access to credential table is blocked: {table_match.group(0)}"
    return None


class SqlQueryTool(Tool):
    name = "sql_query"
    prompt_hint = (
        "Read-only SELECT queries against the application database. Writes and DDL are "
        "rejected by design and credential tables are blocked — do not try to work "
        "around a rejection."
    )
    description = (
        "Run read-only SQL SELECT queries against the application database, "
        "or trigger special server operations like 'reindex_knowledge'."
    )
    parameters = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "SQL SELECT statement, OR a special operation name",
            },
            "operation": {
                "type": "string",
                "enum": list(_SPECIAL_OPS),
                "description": "Special server-side operation (alternative to query)",
            },
            "params": {
                "type": "object",
                "description": "Parameters for the query or operation",
            },
        },
    }

    async def execute(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        operation = params.get("operation")
        query = params.get("query", "")
        op_params = params.get("params", {})

        # Handle special operations
        if operation == "reindex_knowledge" or query == "reindex_knowledge":
            return await self._reindex_knowledge(op_params, context)

        # Validate it's a single read-only SELECT (safety check)
        validation_error = _validate_readonly_select(query)
        if validation_error:
            return {"error": validation_error}

        if context.db_session is None:
            return {"error": "No database session available"}

        try:
            from sqlalchemy import text
            result = await context.db_session.execute(text(query), op_params)
            rows = [dict(row._mapping) for row in result]
            return {"rows": rows, "row_count": len(rows)}
        except Exception as e:
            _log.warning("sql_query failed: %s | query: %.200s", e, query)
            return {"error": f"Query failed: {e}"}

    async def _reindex_knowledge(self, op_params: dict, context: ToolContext) -> dict:
        """Trigger reindex of knowledge. Without fs_path, reindexes entire project knowledge directory."""
        from pathlib import Path

        fs_path = op_params.get("fs_path")

        if context.db_session is None:
            return {"error": "No database session available"}

        if not fs_path:
            try:
                from agent_core.knowledge.index import index_directory

                knowledge_dir = Path(context.knowledge_dir())
                if not knowledge_dir.exists():
                    return {"error": f"Knowledge directory not found: {knowledge_dir}"}
                stats = await index_directory(
                    directory=knowledge_dir,
                    project_id=context.project_id,
                    db_session=context.db_session,
                )
                await context.db_session.commit()
                return {"success": True, "stats": stats}
            except Exception as e:
                _log.warning("reindex_knowledge (full) failed: %s", e, exc_info=True)
                return {"error": f"Reindex failed: {e}"}

        try:
            from agent_core.knowledge.index import reindex_one

            path = Path(fs_path)
            if not path.is_absolute():
                path = Path(context.knowledge_dir()) / fs_path
            result = await reindex_one(
                fs_path=str(path),
                project_id=context.project_id,
                db_session=context.db_session,
            )
            await context.db_session.commit()
            return result
        except Exception as e:
            _log.warning("reindex_knowledge (single) failed for %s: %s", fs_path, e, exc_info=True)
            return {"error": f"Reindex failed: {e}"}
