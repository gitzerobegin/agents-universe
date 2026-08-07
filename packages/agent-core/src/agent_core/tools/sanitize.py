"""Sanitize sensitive values from tool input/output before emitting events or persisting."""
from __future__ import annotations

import re
from typing import Any

_REDACTED = "***REDACTED***"

_SENSITIVE_KEYS = re.compile(
    r"(token|access_token|refresh_token|api_key|x-api-key|secret|password"
    r"|cookie|authorization|private_key|client_secret|bearer)",
    re.IGNORECASE,
)

_BEARER_RE = re.compile(r"(Bearer\s+)\S+", re.IGNORECASE)
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
_PEM_RE = re.compile(r"-----BEGIN [A-Z ]+KEY-----[\s\S]+?-----END [A-Z ]+KEY-----")


def sanitize_value(value: Any, key: str = "") -> Any:
    """Redact a single value if its key looks sensitive."""
    if _SENSITIVE_KEYS.search(key):
        return _REDACTED
    if isinstance(value, str):
        return _sanitize_string(value)
    return value


def _sanitize_string(s: str) -> str:
    """Redact inline tokens/JWTs/PEM keys within a string."""
    s = _BEARER_RE.sub(r"\1" + _REDACTED, s)
    s = _JWT_RE.sub(_REDACTED, s)
    s = _PEM_RE.sub(_REDACTED, s)
    return s


def sanitize_dict(d: dict[str, Any], *, depth: int = 0) -> dict[str, Any]:
    """Recursively sanitize a dict, redacting values for sensitive keys."""
    if depth > 8:
        return d
    result = {}
    for key, value in d.items():
        if _SENSITIVE_KEYS.search(key):
            result[key] = _REDACTED
        elif isinstance(value, dict):
            result[key] = sanitize_dict(value, depth=depth + 1)
        elif isinstance(value, list):
            result[key] = [
                sanitize_dict(item, depth=depth + 1) if isinstance(item, dict)
                else (_REDACTED if _SENSITIVE_KEYS.search(key) else item)
                for item in value
            ]
        elif isinstance(value, str):
            result[key] = _sanitize_string(value)
        else:
            result[key] = value
    return result


def sanitize_tool_output(output: dict[str, Any]) -> dict[str, Any]:
    """Sanitize tool execution output before emitting/persisting."""
    return sanitize_dict(output)


def sanitize_tool_input(input_args: dict[str, Any]) -> dict[str, Any]:
    """Sanitize tool input args before emitting (removes secrets from event payloads)."""
    return sanitize_dict(input_args)
