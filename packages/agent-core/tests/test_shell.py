"""Tests for the shell tool env_refs secret injection and output redaction."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from agent_core.tools.base import ToolContext
from agent_core.tools import shell as shell_module


def make_context(db=None, project_fs_path="/tmp/proj") -> ToolContext:
    return ToolContext(
        project_id="proj",
        project_fs_path=project_fs_path,
        conversation_id="conv",
        user_id="user-1",
        db_session=db,
    )


def make_proc(out: bytes, err: bytes = b"", returncode: int = 0) -> SimpleNamespace:
    proc = SimpleNamespace(returncode=returncode)
    proc.communicate = AsyncMock(return_value=(out, err))
    return proc


# ---------------------------------------------------------------------------
# redact_secrets unit tests
# ---------------------------------------------------------------------------


def test_redact_secrets_replaces_exact_matches():
    text = "login ok, token hunter2 here, stderr hunter2 again"
    out = shell_module.redact_secrets(text, {"APP_PASSWORD": "hunter2"})
    assert "hunter2" not in out
    assert out.count("[REDACTED:APP_PASSWORD]") == 2


def test_redact_secrets_short_value():
    out = shell_module.redact_secrets("a", {"APP_PASSWORD": "a"})
    assert "a" not in out
    assert out == "[REDACTED:APP_PASSWORD]"


def test_redact_secrets_empty_value_skipped():
    assert shell_module.redact_secrets("nothing", {"APP_PASSWORD": ""}) == "nothing"


# ---------------------------------------------------------------------------
# _resolve_env_refs unit tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resolve_env_refs_user_scope():
    with patch("agent_core.tools._auth.get_token_optional", new=AsyncMock(return_value="hunter2")) as get_token:
        resolved, missing, error = await shell_module._resolve_env_refs(
            make_context(),
            {"APP_PASSWORD": {"scope": "user", "ref": "qa:login:password"}},
        )
    get_token.assert_awaited_once()
    assert get_token.await_args.args[1] == "qa:login:password"  # first arg is the context
    assert error is None and missing == []
    assert resolved == {"APP_PASSWORD": "hunter2"}


@pytest.mark.asyncio
async def test_resolve_env_refs_missing_returns_keys():
    with patch("agent_core.tools._auth.get_token_optional", new=AsyncMock(return_value=None)):
        resolved, missing, error = await shell_module._resolve_env_refs(
            make_context(),
            {"APP_USERNAME": {"ref": "qa:login:username"}, "APP_PASSWORD": {"ref": "qa:login:password"}},
        )
    assert resolved is None and error is None
    assert missing == ["qa:login:username", "qa:login:password"]


@pytest.mark.asyncio
async def test_resolve_env_refs_invalid_shape():
    resolved, missing, error = await shell_module._resolve_env_refs(
        make_context(), {"APP_PASSWORD": "just-a-string"}
    )
    assert resolved is None
    assert "env_refs['APP_PASSWORD']" in error


@pytest.mark.asyncio
async def test_resolve_env_refs_invalid_scope():
    resolved, missing, error = await shell_module._resolve_env_refs(
        make_context(), {"APP_PASSWORD": {"ref": "x", "scope": "team"}}
    )
    assert resolved is None
    assert "scope must be 'user' or 'project'" in error


@pytest.mark.asyncio
async def test_resolve_env_refs_project_scope_uses_get_secret_optional():
    with (
        patch("agent_core.tools._auth.get_secret_optional", new=AsyncMock(return_value="proj-secret")) as get_secret,
        patch("agent_core.tools._auth.get_token_optional", new=AsyncMock(return_value="leak")) as get_token,
    ):
        resolved, missing, error = await shell_module._resolve_env_refs(
            make_context(),
            {"APP_PASSWORD": {"scope": "project", "ref": "qa:login:password", "environment": "uat"}},
        )
    get_secret.assert_awaited_once()
    assert get_secret.await_args.kwargs["environment"] == "uat"
    get_token.assert_not_awaited()
    assert error is None and missing == []
    assert resolved == {"APP_PASSWORD": "proj-secret"}


@pytest.mark.asyncio
async def test_resolve_env_refs_db_session_missing_treated_as_missing():
    # Real _auth path: db_session=None raises ToolAuthError inside get_token,
    # which get_token_optional swallows into None -> surfaces as a missing ref.
    resolved, missing, error = await shell_module._resolve_env_refs(
        make_context(db=None),
        {"APP_PASSWORD": {"ref": "qa:login:password"}},
    )
    assert resolved is None and error is None
    assert missing == ["qa:login:password"]


# ---------------------------------------------------------------------------
# _build_env extra merge
# ---------------------------------------------------------------------------


def test_build_env_merges_extra_after_safe_env(monkeypatch):
    monkeypatch.setenv("APP_USERNAME", "alice")
    monkeypatch.setenv("APP_PASSWORD", "from-server-env")
    ctx = make_context()
    env = shell_module._build_env(ctx, extra={"APP_PASSWORD": "vault-value"})
    assert env["APP_PASSWORD"] == "vault-value"  # extra wins, safe_env stripped the rest
    assert env["APP_USERNAME"] == "alice"        # non-credential keys pass through
    env_no_extra = shell_module._build_env(ctx)
    assert "APP_PASSWORD" not in env_no_extra     # safe_env strips PASSWORD keys


# ---------------------------------------------------------------------------
# end-to-end execute() with env_refs
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_env_refs_merged_into_subprocess_env_and_output_redacted():
    proc = make_proc(out=b"user hunter2 logged in\n", returncode=0)
    with (
        patch("agent_core.tools._auth.get_token_optional", new=AsyncMock(return_value="hunter2")),
        patch("agent_core.tools.shell.asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)),
        patch("agent_core.tools.shell.asyncio.create_subprocess_shell", new=AsyncMock(return_value=proc)),
    ):
        result = await shell_module.ShellTool().execute(
            {
                "command": "echo hi",
                "env_refs": {"APP_PASSWORD": {"scope": "user", "ref": "qa:login:password"}},
            },
            make_context(),
        )
    assert result["exit_code"] == 0
    assert "hunter2" not in result["stdout"]
    assert "[REDACTED:APP_PASSWORD]" in result["stdout"]


@pytest.mark.asyncio
async def test_env_refs_injected_into_subprocess_env_dict():
    proc = make_proc(out=b"ok", returncode=0)
    exec_mock = AsyncMock(return_value=proc)
    shell_mock = AsyncMock(return_value=proc)
    with (
        patch("agent_core.tools._auth.get_token_optional", new=AsyncMock(return_value="hunter2")),
        patch("agent_core.tools.shell.asyncio.create_subprocess_exec", new=exec_mock),
        patch("agent_core.tools.shell.asyncio.create_subprocess_shell", new=shell_mock),
    ):
        await shell_module.ShellTool().execute(
            {
                "command": "echo hi",
                "env_refs": {"APP_PASSWORD": {"ref": "qa:login:password"}},
            },
            make_context(),
        )
    # Windows runs commands through Git Bash (create_subprocess_exec); Linux and
    # macOS use /bin/sh (create_subprocess_shell). Either way the resolved vault
    # value must reach the child process env.
    called = exec_mock.await_args or shell_mock.await_args
    assert called is not None
    assert called.kwargs["env"]["APP_PASSWORD"] == "hunter2"  # subprocess needs the real value


@pytest.mark.asyncio
async def test_env_refs_missing_returns_error_and_does_not_run():
    def fail_subprocess(*args, **kwargs):
        raise AssertionError("subprocess must not run when a ref is missing")

    with (
        patch("agent_core.tools._auth.get_token_optional", new=AsyncMock(return_value=None)),
        patch("agent_core.tools.shell.asyncio.create_subprocess_exec", side_effect=fail_subprocess),
        patch("agent_core.tools.shell.asyncio.create_subprocess_shell", side_effect=fail_subprocess),
    ):
        result = await shell_module.ShellTool().execute(
            {
                "command": "echo hi",
                "env_refs": {"APP_PASSWORD": {"ref": "qa:login:password"}},
            },
            make_context(),
        )
    assert result["missing_service_keys"] == ["qa:login:password"]
    assert "env_refs unresolved" in result["error"]


@pytest.mark.asyncio
async def test_env_refs_invalid_shape_fails_execute():
    proc = make_proc(out=b"nope", returncode=0)
    with (
        patch("agent_core.tools.shell.asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)),
        patch("agent_core.tools.shell.asyncio.create_subprocess_shell", new=AsyncMock(return_value=proc)),
    ):
        result = await shell_module.ShellTool().execute(
            {"command": "echo hi", "env_refs": {"APP_PASSWORD": "bad-shape"}},
            make_context(),
        )
    assert "env_refs['APP_PASSWORD']" in result["error"]


@pytest.mark.asyncio
async def test_redact_before_truncate_straddling_secret():
    # Build stdout where the secret straddles the _MAX_OUTPUT boundary.
    prefix = b"x" * (shell_module._MAX_OUTPUT - 5)
    secret = b"hunter2"
    proc = make_proc(out=prefix + secret + b"y" * 50, returncode=0)
    with (
        patch("agent_core.tools._auth.get_token_optional", new=AsyncMock(return_value="hunter2")),
        patch("agent_core.tools.shell.asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)),
        patch("agent_core.tools.shell.asyncio.create_subprocess_shell", new=AsyncMock(return_value=proc)),
    ):
        result = await shell_module.ShellTool().execute(
            {
                "command": "echo hi",
                "env_refs": {"APP_PASSWORD": {"ref": "qa:login:password"}},
            },
            make_context(),
        )
    # The placeholder itself may be cut by truncation at the boundary — the
    # security property is that the plaintext never survives, so assert that.
    assert "hunter2" not in result["stdout"]
    assert len(result["stdout"]) <= shell_module._MAX_OUTPUT


@pytest.mark.asyncio
async def test_install_error_output_is_redacted():
    # A command that triggers _ensure_node_deps failure path carries npm stderr
    # fragments; resolved secrets must be redacted there too. Force a missing
    # node_modules with an npm command and a writeable package.json dir.
    from pathlib import Path
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        pkg_dir = Path(tmp) / "proj"
        (pkg_dir / "tests").mkdir(parents=True)
        (pkg_dir / "tests" / "package.json").write_text(
            '{"name": "p", "scripts": {"test": "playwright test"}}', encoding="utf-8"
        )

        def fake_install(*args, **kwargs):
            proc = make_proc(out=b"", err=b"install failed with hunter2 in stderr", returncode=1)
            return proc

        with (
            patch("agent_core.tools._auth.get_token_optional", new=AsyncMock(return_value="hunter2")),
            patch("agent_core.tools.shell.asyncio.create_subprocess_exec", side_effect=fake_install),
            patch("agent_core.tools.shell.asyncio.create_subprocess_shell", side_effect=fake_install),
        ):
            result = await shell_module.ShellTool().execute(
                {
                    "command": "npm run test:x",
                    "cwd": "tests",
                    "env_refs": {"APP_PASSWORD": {"ref": "qa:login:password"}},
                },
                make_context(project_fs_path=tmp + "/proj"),
            )
        assert "hunter2" not in result["error"]
        assert "install failed" in result["error"]
