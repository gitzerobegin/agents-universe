"""Tests for api_request secret resolution (user tokens + multi-secret auth)."""
import base64
from unittest.mock import AsyncMock, patch

import pytest

from agent_core.tools.api_request import ApiRequestTool
from agent_core.tools.base import ToolContext


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._payload


class FakeSession:
    """Records request_user_selection calls; returns the configured result."""

    def __init__(self, result="allow"):
        self.result = result
        self.calls = []

    async def request_user_selection(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


def make_context(http=None, session=None) -> ToolContext:
    return ToolContext(
        project_id="proj",
        project_fs_path="/tmp/proj",
        conversation_id="conv",
        user_id="user-1",
        db_session=None,
        http_client=http,
        session=session,
    )


async def _run(params, http, session=None):
    return await ApiRequestTool().execute(params, make_context(http=http, session=session))


def _sent_headers(http) -> dict:
    return http.request.await_args.kwargs["headers"]


@pytest.mark.asyncio
async def test_user_scope_bearer_resolves_token():
    http = AsyncMock()
    http.request.return_value = FakeResponse(200, {"ok": True})
    session = FakeSession()

    with patch("agent_core.tools._auth.get_token_optional", new=AsyncMock(return_value="tok-123")):
        result = await _run(
            {
                "integration_key": "svc",
                "method": "GET",
                "path": "/health",
                "base_url": "https://api.example.com",
                "auth_type": "bearer",
                "secret_ref": "svc:token",
                "secret_scope": "user",
            },
            http,
            session,
        )

    assert result["status"] == 200
    assert _sent_headers(http)["Authorization"] == "Bearer tok-123"
    assert session.calls == []  # no prompt needed when token exists


@pytest.mark.asyncio
async def test_user_scope_missing_token_prompts_with_user_vault_flag():
    http = AsyncMock()
    http.request.return_value = FakeResponse(200, {"ok": True})
    session = FakeSession(result="secret_saved")

    with patch(
        "agent_core.tools._auth.get_token_optional",
        new=AsyncMock(side_effect=[None, "tok-after-prompt"]),
    ):
        result = await _run(
            {
                "integration_key": "svc",
                "method": "GET",
                "path": "/health",
                "base_url": "https://api.example.com",
                "auth_type": "bearer",
                "secret_ref": "svc:token",
                "secret_scope": "user",
            },
            http,
            session,
        )

    assert result["status"] == 200
    prompt = session.calls[0]
    assert prompt["service_key"] == "svc:token"
    assert prompt["secret"] is True
    assert prompt["save_to_user_tokens"] is True
    assert prompt["save_to_project_secrets"] is False
    assert _sent_headers(http)["Authorization"] == "Bearer tok-after-prompt"


@pytest.mark.asyncio
async def test_project_scope_missing_token_prompts_to_project_secrets():
    http = AsyncMock()
    http.request.return_value = FakeResponse(200, {"ok": True})
    session = FakeSession(result="secret_saved")

    with patch(
        "agent_core.tools._auth.get_secret_optional",
        new=AsyncMock(side_effect=[None, "proj-secret"]),
    ):
        result = await _run(
            {
                "integration_key": "svc",
                "method": "GET",
                "path": "/health",
                "base_url": "https://api.example.com",
                "auth_type": "bearer",
                "secret_ref": "svc:token",
                "secret_scope": "project",
            },
            http,
            session,
        )

    assert result["status"] == 200
    prompt = session.calls[0]
    assert prompt["save_to_project_secrets"] is True
    assert prompt["save_to_user_tokens"] is False
    assert _sent_headers(http)["Authorization"] == "Bearer proj-secret"


@pytest.mark.asyncio
async def test_basic_auth_uses_multi_secret_refs():
    http = AsyncMock()
    http.request.return_value = FakeResponse(200, {"ok": True})

    with patch(
        "agent_core.tools._auth.get_token_optional",
        new=AsyncMock(side_effect=["svc-user", "svc-pass"]),
    ):
        result = await _run(
            {
                "integration_key": "svc",
                "method": "GET",
                "path": "/health",
                "base_url": "https://api.example.com",
                "auth_type": "basic",
                "secret_refs": {"username": "svc:user", "password": "svc:pass"},
                "secret_scope": "user",
            },
            http,
        )

    assert result["status"] == 200
    expected = "Basic " + base64.b64encode(b"svc-user:svc-pass").decode()
    assert _sent_headers(http)["Authorization"] == expected


@pytest.mark.asyncio
async def test_custom_header_with_multi_secret_template():
    http = AsyncMock()
    http.request.return_value = FakeResponse(200, {"ok": True})

    with patch(
        "agent_core.tools._auth.get_token_optional",
        new=AsyncMock(side_effect=["u1", "p1"]),
    ):
        result = await _run(
            {
                "integration_key": "svc",
                "method": "GET",
                "path": "/health",
                "base_url": "https://api.example.com",
                "auth_type": "custom_header",
                "auth_header_name": "X-Service-Auth",
                "auth_prefix": "{username}:{password}",
                "secret_refs": {"username": "svc:user", "password": "svc:pass"},
                "secret_scope": "user",
            },
            http,
        )

    assert result["status"] == 200
    assert _sent_headers(http)["X-Service-Auth"] == "u1:p1"


@pytest.mark.asyncio
async def test_body_field_auth_injects_json_body():
    http = AsyncMock()
    http.request.return_value = FakeResponse(200, {"ok": True})

    with patch("agent_core.tools._auth.get_token_optional", new=AsyncMock(return_value="k-9")):
        result = await _run(
            {
                "integration_key": "svc",
                "method": "POST",
                "path": "/submit",
                "base_url": "https://api.example.com",
                "auth_type": "body_field",
                "auth_field_name": "apiKey",
                "secret_ref": "svc:key",
                "secret_scope": "user",
                "json_body": {"q": 1},
            },
            http,
        )

    assert result["status"] == 200
    assert http.request.await_args.kwargs["json"] == {"q": 1, "apiKey": "k-9"}


@pytest.mark.asyncio
async def test_missing_secret_after_prompt_returns_error():
    session = FakeSession(result="secret_saved")

    with patch("agent_core.tools._auth.get_token_optional", new=AsyncMock(return_value=None)):
        result = await _run(
            {
                "integration_key": "svc",
                "method": "GET",
                "path": "/health",
                "base_url": "https://api.example.com",
                "auth_type": "bearer",
                "secret_ref": "svc:token",
                "secret_scope": "user",
            },
            AsyncMock(),
            session,
        )

    assert "not available after prompt" in result["error"]
