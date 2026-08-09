"""Generic third-party API request tool.

Allows agents to call customer-configured HTTP APIs using secret_ref for
authentication. Secrets are resolved server-side; plaintext never reaches the LLM.
"""
from __future__ import annotations

import base64
import ipaddress
import logging
import re
import time
import uuid
from typing import Any
from urllib.parse import urlparse

import httpx

from .base import Tool, ToolContext
from ._http import ensure_http_client

_log = logging.getLogger(__name__)

_SENSITIVE_HEADER_RE = re.compile(
    r"authorization|cookie|x-api-key|api-key|token|secret|password|bearer",
    re.IGNORECASE,
)

_SENSITIVE_FIELD_RE = re.compile(
    r"token|secret|password|cookie|authorization|api_key|credential|private_key",
    re.IGNORECASE,
)

_SAFE_RESPONSE_HEADER_BLOCKLIST = frozenset({"set-cookie", "www-authenticate"})

_METADATA_IP = "169.254.169.254"


def _is_sensitive_header(name: str) -> bool:
    return bool(_SENSITIVE_HEADER_RE.search(name))


def _is_private_ip(host: str) -> bool:
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (
        addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_unspecified
        or addr.is_private
        or str(addr) == _METADATA_IP
    )


def _validate_url_safety(url: str, allowed_hosts: list[str] | None) -> str | None:
    """Return an error message if the URL is unsafe, or None if OK."""
    try:
        parsed = urlparse(url)
    except Exception as exc:
        return f"Failed to parse URL: {exc}"

    if parsed.scheme not in ("http", "https"):
        return f"Scheme must be http or https, got: {parsed.scheme!r}"

    host = parsed.hostname
    if not host:
        return "URL has no hostname"

    if allowed_hosts and host.lower() not in [h.lower() for h in allowed_hosts]:
        return (
            f"Host {host!r} is not in allowed_hosts {allowed_hosts}. "
            "Set allowed_hosts to permit this target."
        )

    import os
    allow_private = os.environ.get("THIRD_PARTY_API_ALLOW_PRIVATE", "").lower() in (
        "1", "true", "yes"
    )
    if not allow_private and _is_private_ip(host):
        return f"Target IP {host!r} is in a blocked range (loopback/private/link-local/multicast)"

    try:
        from ._ssrf import validate_url as ssrf_validate_url
        ssrf_validate_url(url, allow_any_port=True)
    except Exception as exc:
        return f"SSRF check failed: {exc}"

    return None


def _redact_sensitive_fields(obj: Any, depth: int = 0, max_depth: int = 10) -> Any:
    if depth >= max_depth:
        return obj
    if isinstance(obj, dict):
        return {
            k: "[REDACTED]" if _SENSITIVE_FIELD_RE.search(str(k)) else _redact_sensitive_fields(v, depth + 1, max_depth)
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_redact_sensitive_fields(item, depth + 1, max_depth) for item in obj]
    return obj


def _extract_json_path(data: Any, path: str) -> Any:
    parts = path.split(".")
    current = data
    for part in parts:
        if not part:
            continue
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
        if current is None:
            return None
    return current


class ApiRequestTool(Tool):
    name = "api_request"
    description = (
        "Call a customer-configured third-party HTTP API. "
        "Authentication is handled server-side via secret_ref — "
        "plaintext secrets never appear in tool results."
    )
    parameters = {
        "type": "object",
        "required": ["integration_key", "method", "path"],
        "properties": {
            "integration_key": {
                "type": "string",
                "description": "Integration identifier from integrations/custom-api knowledge or project memory",
            },
            "endpoint_key": {
                "type": "string",
                "description": "Named endpoint from the integration catalog (preferred over raw path)",
            },
            "environment": {
                "type": "string",
                "description": "Target environment (dev/uat/int/prd)",
            },
            "method": {
                "type": "string",
                "enum": ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"],
            },
            "path": {
                "type": "string",
                "description": "Relative URL path (e.g. /api/v1/customers/{id}). Must not be a full URL.",
            },
            "path_params": {
                "type": "object",
                "description": "Path parameter substitutions",
            },
            "query_params": {
                "type": "object",
                "description": "URL query parameters",
            },
            "headers": {
                "type": "object",
                "description": "Additional headers (auth headers are forbidden)",
            },
            "json_body": {
                "description": "JSON request body",
            },
            "auth_type": {
                "type": "string",
                "enum": ["bearer", "api_key_header", "basic", "cookie", "custom_header", "body_field", "none"],
                "default": "bearer",
            },
            "secret_ref": {
                "type": "string",
                "description": "Secret reference key (e.g. third_party:crm:uat). Resolved server-side. Used for single-secret auth.",
            },
            "secret_refs": {
                "type": "object",
                "description": "Multi-secret references for auth types needing multiple values (e.g. basic auth). Keys are placeholder names, values are secret_ref keys. e.g. {\"username\": \"svc:user\", \"password\": \"svc:pass\"}.",
            },
            "secret_scope": {
                "type": "string",
                "enum": ["project", "user"],
                "default": "project",
                "description": "Secret lookup scope: 'project' checks project secrets then user tokens; 'user' checks user tokens only",
            },
            "auth_header_name": {
                "type": "string",
                "description": "Header name for api_key_header/custom_header auth types",
            },
            "auth_prefix": {
                "type": "string",
                "description": "Value prefix for custom_header (e.g. 'Token '). Supports placeholders for multi-secret: '{username}:{password}'",
            },
            "auth_field_name": {
                "type": "string",
                "description": "JSON body field name for body_field auth type (e.g. 'apiKey')",
            },
            "response_mode": {
                "type": "string",
                "enum": ["json", "text", "status", "headers_only"],
                "default": "json",
            },
            "response_json_path": {
                "type": "string",
                "description": "JSONPath-like dot notation to extract response subset (e.g. 'data.items')",
            },
            "max_response_chars": {
                "type": "integer",
                "default": 20000,
                "maximum": 100000,
            },
            "base_url": {
                "type": "string",
                "description": "Override base URL (must match allowed_hosts). Normally resolved from integration config.",
            },
            "allowed_hosts": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Allowed target hostnames for this request",
            },
            "timeout_seconds": {
                "type": "integer",
                "default": 30,
                "maximum": 120,
            },
            "require_confirmation": {
                "type": "boolean",
                "default": False,
                "description": "Force user confirmation before sending",
            },
        },
    }

    async def execute(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        integration_key: str = params["integration_key"]
        method: str = params["method"].upper()
        path: str = params["path"]
        environment: str | None = params.get("environment")
        auth_type: str = params.get("auth_type", "bearer")
        secret_ref: str | None = params.get("secret_ref")
        response_mode: str = params.get("response_mode", "json")
        response_json_path: str | None = params.get("response_json_path")
        max_response_chars: int = min(params.get("max_response_chars", 20000), 100000)
        timeout_seconds: int = min(params.get("timeout_seconds", 30), 120)
        require_confirmation: bool = params.get("require_confirmation", False)
        allowed_hosts: list[str] | None = params.get("allowed_hosts")
        path_params: dict[str, str] = params.get("path_params") or {}
        query_params: dict[str, Any] = params.get("query_params") or {}
        extra_headers: dict[str, str] = params.get("headers") or {}
        json_body = params.get("json_body")
        auth_header_name: str | None = params.get("auth_header_name")
        auth_prefix: str | None = params.get("auth_prefix")

        # 1. Validate extra headers do not contain sensitive keys
        for header_name in extra_headers:
            if _is_sensitive_header(header_name):
                return {
                    "error": (
                        f"Header {header_name!r} is forbidden. "
                        "Auth headers must be provided via secret_ref and auth_type."
                    ),
                    "forbidden_header": header_name,
                }

        # 2. Validate path is relative
        if path.lower().startswith(("http://", "https://")):
            return {
                "error": "path must be a relative URL path, not a full URL. Use base_url for the base.",
                "path": path,
            }

        # 3. Resolve base_url
        base_url: str | None = params.get("base_url")
        if not base_url:
            env_suffix = f"_{environment.upper()}" if environment else ""
            cfg_key = f"THIRD_PARTY_{integration_key.upper()}_BASE_URL{env_suffix}"
            base_url = context.cfg(cfg_key)
        if not base_url and environment:
            fallback_key = f"THIRD_PARTY_{integration_key.upper()}_BASE_URL"
            base_url = context.cfg(fallback_key)
        if not base_url:
            return {
                "error": (
                    f"No base URL configured for integration {integration_key!r}. "
                    f"Set THIRD_PARTY_{integration_key.upper()}_BASE_URL "
                    f"(or _BASE_URL_{(environment or 'ENV').upper()}) in integration settings, "
                    "or pass base_url parameter."
                ),
                "integration_key": integration_key,
            }

        # 4. Substitute path params and build full URL
        resolved_path = path
        for key, value in path_params.items():
            resolved_path = resolved_path.replace(f"{{{key}}}", str(value))
        try:
            resolved_path = resolved_path.format(**path_params)
        except (KeyError, IndexError, ValueError):
            pass

        full_url = base_url.rstrip("/") + "/" + resolved_path.lstrip("/")

        # 5. SSRF / allowlist validation
        safety_error = _validate_url_safety(full_url, allowed_hosts)
        if safety_error:
            return {"error": f"URL safety check failed: {safety_error}", "url": full_url}

        # 6. Write-operation or prod confirmation
        needs_confirmation = (
            require_confirmation
            or method in ("POST", "PUT", "PATCH", "DELETE")
            or (environment or "").lower().startswith(("prd", "prod", "production"))
        )
        if needs_confirmation:
            session = getattr(context, "session", None)
            if session:
                prompt_id = str(uuid.uuid4())
                try:
                    confirm_result = await session.request_user_selection(
                        prompt_id=prompt_id,
                        field_key=f"api_request_confirm_{prompt_id}",
                        question=f"Allow {method} {full_url}?",
                        kind="selection",
                        options=[
                            {"label": "Allow", "value": "allow"},
                            {"label": "Deny", "value": "deny"},
                        ],
                        allow_other=False,
                        task_id=context.current_task_id,
                        timeout=120.0,
                    )
                except RuntimeError:
                    return {"error": "Confirmation prompt timed out", "cancelled": True}
                if confirm_result != "allow":
                    return {"error": "Request denied by user", "cancelled": True}

        # 7. Secret resolution - supports single secret_ref or multi secret_refs
        secrets: dict[str, str] = {}  # placeholder -> plaintext value

        if auth_type != "none":
            secret_refs_map: dict[str, str] = {}
            if params.get("secret_refs"):
                secret_refs_map = dict(params["secret_refs"])
            elif secret_ref:
                secret_refs_map = {"_default": secret_ref}

            secret_scope = params.get("secret_scope", "project")
            save_to_user = secret_scope == "user"

            from ._auth import get_secret_optional, get_token_optional

            for placeholder, skey in secret_refs_map.items():
                if save_to_user:
                    val = await get_token_optional(context, skey)
                else:
                    val = await get_secret_optional(context, skey, environment=environment)
                if val is None:
                    session = getattr(context, "session", None)
                    if session:
                        prompt_id = str(uuid.uuid4())
                        try:
                            prompt_result = await session.request_user_selection(
                                prompt_id=prompt_id,
                                field_key=skey,
                                question=f"API token required for {integration_key} ({environment or 'default'}): {skey}",
                                kind="text",
                                secret=True,
                                task_id=context.current_task_id,
                                service_key=skey,
                                environment=environment,
                                save_to_user_tokens=save_to_user,
                                save_to_project_secrets=not save_to_user,
                                options=[],
                                timeout=300.0,
                            )
                        except RuntimeError:
                            return {
                                "error": f"Secret prompt for {skey!r} timed out",
                                "secret_ref": skey,
                            }
                        if prompt_result == "secret_saved":
                            if context.db_session:
                                await context.db_session.commit()
                            if save_to_user:
                                val = await get_token_optional(context, skey)
                            else:
                                val = await get_secret_optional(context, skey, environment=environment)
                    if not val:
                        return {
                            "error": f"Secret {skey!r} not available after prompt",
                            "secret_ref": skey,
                        }
                secrets[placeholder] = val

        # Single-secret convenience (for single secret_ref backward compat)
        _secret = secrets.get("_default")

        # 8. Build request headers with auth injection
        request_headers: dict[str, str] = dict(extra_headers)

        def _first_secret() -> str | None:
            """Return the single secret value for single-secret auth types."""
            return _secret or next(iter(secrets.values()), None)

        if auth_type != "none" and secrets:
            if auth_type == "bearer":
                request_headers["Authorization"] = f"Bearer {_first_secret()}"
            elif auth_type == "api_key_header":
                header = auth_header_name or "X-API-Key"
                request_headers[header] = _first_secret()
            elif auth_type == "basic":
                user = secrets.get("username", "")
                pwd = secrets.get("password", _secret or "")
                encoded = base64.b64encode(f"{user}:{pwd}".encode()).decode()
                request_headers["Authorization"] = f"Basic {encoded}"
            elif auth_type == "cookie":
                request_headers["Cookie"] = _first_secret()
            elif auth_type == "custom_header":
                if not auth_header_name:
                    return {
                        "error": "auth_header_name is required when auth_type is 'custom_header'",
                    }
                if auth_prefix and "{" in auth_prefix:
                    # Multi-secret template: e.g. "{username}:{password}"
                    try:
                        request_headers[auth_header_name] = auth_prefix.format(**secrets)
                    except KeyError as exc:
                        return {
                            "error": f"auth_prefix placeholder {exc} not found in secret_refs",
                        }
                else:
                    request_headers[auth_header_name] = f"{auth_prefix or ''}{_first_secret()}"
            elif auth_type == "body_field":
                field_name = params.get("auth_field_name")
                if not field_name:
                    return {
                        "error": "auth_field_name is required when auth_type is 'body_field'",
                    }
                if json_body is None:
                    json_body = {}
                json_body[field_name] = _first_secret()

        # 9. Send request
        http = ensure_http_client(context, target_url=full_url)
        parsed_host = urlparse(full_url).hostname or full_url

        _log.warning(
            "api_request: %s %s | integration=%r env=%r status=pending",
            method, f"{parsed_host}{resolved_path}", integration_key, environment,
        )

        t0 = time.monotonic()
        try:
            request_kwargs: dict[str, Any] = {
                "headers": request_headers,
                "timeout": float(timeout_seconds),
            }
            if query_params:
                request_kwargs["params"] = query_params
            if json_body is not None and method not in ("GET", "HEAD", "DELETE"):
                request_kwargs["json"] = json_body

            response = await http.request(method, full_url, **request_kwargs)
        except httpx.TimeoutException:
            _log.warning(
                "api_request timeout: %s %s | integration=%r env=%r",
                method, parsed_host, integration_key, environment,
            )
            return {"error": f"Request timed out after {timeout_seconds}s", "integration_key": integration_key}
        except httpx.RequestError as exc:
            _log.warning(
                "api_request network error: %s %s | integration=%r env=%r | %s",
                method, parsed_host, integration_key, environment, exc,
            )
            return {"error": f"Network error: {exc}", "integration_key": integration_key}

        duration_ms = int((time.monotonic() - t0) * 1000)
        response_text = response.text
        response_size = len(response_text)

        _log.warning(
            "api_request: %s %s | integration=%r env=%r status=%d duration_ms=%d response_bytes=%d",
            method, f"{parsed_host}{resolved_path}",
            integration_key, environment,
            response.status_code, duration_ms, response_size,
        )

        # 10. Process response
        content_type = response.headers.get("content-type", "")
        result: dict[str, Any] = {
            "status": response.status_code,
            "content_type": content_type,
            "truncated": False,
        }
        if secret_ref:
            result["secret_ref"] = secret_ref

        if response_mode == "status":
            result["ok"] = 200 <= response.status_code < 300
            return result

        if response_mode == "headers_only":
            result["headers"] = {
                k: v
                for k, v in response.headers.items()
                if k.lower() not in _SAFE_RESPONSE_HEADER_BLOCKLIST
            }
            return result

        if response_mode == "text":
            truncated = len(response_text) > max_response_chars
            result["body"] = response_text[:max_response_chars]
            result["truncated"] = truncated
            return result

        # response_mode == "json" (default)
        parsed_body: Any
        if "json" in content_type:
            try:
                parsed_body = response.json()
            except Exception:
                truncated = len(response_text) > max_response_chars
                result["body"] = response_text[:max_response_chars]
                result["truncated"] = truncated
                return result
        else:
            parsed_body = response_text

        if response_json_path and isinstance(parsed_body, (dict, list)):
            extracted = _extract_json_path(parsed_body, response_json_path)
            if extracted is not None:
                parsed_body = extracted

        parsed_body = _redact_sensitive_fields(parsed_body)

        if isinstance(parsed_body, str):
            truncated = len(parsed_body) > max_response_chars
            result["body"] = parsed_body[:max_response_chars]
            result["truncated"] = truncated
        else:
            import json as _json
            serialized = _json.dumps(parsed_body, ensure_ascii=False)
            truncated = len(serialized) > max_response_chars
            if truncated:
                result["body"] = serialized[:max_response_chars]
                result["truncated"] = True
            else:
                result["body"] = parsed_body
                result["truncated"] = False

        return result
