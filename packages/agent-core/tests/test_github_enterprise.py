"""Mock tests for GitHub Enterprise create_pr duplicate handling."""
from unittest.mock import AsyncMock

import pytest

from agent_core.tools.github_enterprise import GitHubEnterpriseTool


class FakeResponse:
    def __init__(self, status_code: int, payload):
        self.status_code = status_code
        self._payload = payload
        self.text = ""

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise AssertionError(f"unexpected HTTP status {self.status_code}")


@pytest.mark.asyncio
async def test_create_pr_422_returns_unique_open_pr_as_already_exists():
    http = AsyncMock()
    http.post.return_value = FakeResponse(422, {"message": "Validation Failed"})
    http.get.return_value = FakeResponse(
        200,
        [{
            "number": 42,
            "html_url": "https://ghe.example/pull/42",
            "title": "PROJ-456 implementation",
            "head": {"ref": "feature/PROJ-456"},
            "base": {"ref": "main"},
        }],
    )

    result = await GitHubEnterpriseTool()._op_create_pr(
        {
            "repository": "team/service",
            "title": "PROJ-456 implementation",
            "head_branch": "feature/PROJ-456",
            "base_branch": "main",
        },
        "https://ghe.example/api/v3",
        {},
        http,
    )

    assert result["status"] == "already_exists"
    assert result["number"] == 42
    assert http.get.await_args.kwargs["params"] == {
        "state": "open",
        "head": "team:feature/PROJ-456",
        "base": "main",
        "per_page": 100,
    }


@pytest.mark.asyncio
async def test_create_pr_422_without_unique_match_returns_explicit_error():
    http = AsyncMock()
    http.post.return_value = FakeResponse(422, {})
    http.get.return_value = FakeResponse(200, [])

    result = await GitHubEnterpriseTool()._op_create_pr(
        {
            "repository": "team/service",
            "title": "PROJ-456 implementation",
            "head_branch": "feature/PROJ-456",
            "base_branch": "main",
        },
        "https://ghe.example/api/v3",
        {},
        http,
    )

    assert "error" in result
    assert "no unique open PR" in result["error"]
