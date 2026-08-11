"""Tests for the code_executor tool: sandboxing, path isolation, and bash validation."""
from __future__ import annotations

from pathlib import Path

import pytest

from agent_core.tools.base import ToolContext
from agent_core.tools.code_executor import CodeExecutorTool


def make_context(project_fs_path: str) -> ToolContext:
    return ToolContext(
        project_id="proj",
        project_fs_path=project_fs_path,
        conversation_id="conv",
        user_id="user-1",
        db_session=None,
    )


# ---------------------------------------------------------------------------
# Fixtures - mirror test_shell.py's sibling / guarded-temp pattern
# ---------------------------------------------------------------------------


@pytest.fixture
def sibling_projects(tmp_path):
    """proj-a/proj-b sibling workspaces + a dedicated fake system temp dir."""
    proj_a = tmp_path / "projects" / "proj-a"
    proj_b = tmp_path / "projects" / "proj-b"
    proj_a.mkdir(parents=True)
    proj_b.mkdir(parents=True)
    (proj_a / "local.txt").write_text("local-data", encoding="utf-8")
    (proj_b / "secret.txt").write_text("secret-data", encoding="utf-8")
    fake_temp = tmp_path / "fake-temp"
    fake_temp.mkdir()
    return proj_a, proj_b, fake_temp


@pytest.fixture
def guarded_temp(monkeypatch, sibling_projects):
    """Relocate tempfile.gettempdir() so sibling projects stay outside the guard roots."""
    _, _, fake_temp = sibling_projects
    for var in ("TEMP", "TMP", "TMPDIR"):
        monkeypatch.setenv(var, str(fake_temp))
    return sibling_projects


# ---------------------------------------------------------------------------
# Python guard: cross-project access blocked
# ---------------------------------------------------------------------------


async def test_python_open_sibling_blocked(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "open('../proj-b/secret.txt').read()", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code", 1) != 0
    assert "agent-guard" in result["stderr"]


async def test_python_os_listdir_parent_blocked(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "import os; os.listdir('..')", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code", 1) != 0
    assert "agent-guard" in result["stderr"]


async def test_python_pathlib_rglob_sibling_blocked(sibling_projects, guarded_temp):
    proj_a, proj_b, _ = sibling_projects
    tool = CodeExecutorTool()
    # pathlib.Path.rglob catches OSError (incl. PermissionError) silently,
    # so the guard blocks access but rglob returns an empty list.  The security
    # property is that no sibling files are leaked, not that an error is raised.
    result = await tool.execute(
        {"code": "import pathlib, json; print(json.dumps([str(p) for p in pathlib.Path('../proj-b').rglob('*')]))", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert result["stdout"].strip() == "[]", f"sibling files leaked: {result['stdout']}"
    # And direct os.scandir still raises a clear PermissionError.
    result2 = await tool.execute(
        {"code": "import os; os.scandir('../proj-b')", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result2.get("exit_code", 1) != 0
    assert "agent-guard" in result2["stderr"]


async def test_python_shutil_copy_sibling_blocked(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "import shutil; shutil.copy('local.txt', '../proj-b/x')", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code", 1) != 0
    assert "agent-guard" in result["stderr"]


# ---------------------------------------------------------------------------
# Python guard: in-project operations work
# ---------------------------------------------------------------------------


async def test_python_in_project_read_write(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "data = open('local.txt').read(); open('out.txt','w').write(data); print(data)", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert "local-data" in result["stdout"]
    assert (proj_a / "out.txt").read_text(encoding="utf-8") == "local-data"


async def test_python_import_stdlib(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "import json, math; print(math.sqrt(16))", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert "4.0" in result["stdout"]


async def test_python_output_dir_write(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "import os; open(os.path.join(os.environ['OUTPUT_DIR'],'test_0.png'),'wb').write(b'\\x89PNG')", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    # Image should be moved to media dir
    media_dir = proj_a / ".tmp" / "media" / "conv"
    assert (media_dir / "code_test_0.png").exists()


# ---------------------------------------------------------------------------
# Python guard: blocked imports
# ---------------------------------------------------------------------------


async def test_python_ctypes_blocked_by_guard(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "import ctypes", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code", 1) != 0
    assert "agent-guard" in result["stderr"]


async def test_python_subprocess_blocked_by_guard(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    # Use __import__ to bypass the _BLOCKED_IMPORTS regex; the guard's import
    # hook is the second layer that should still block it.
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "__import__('subprocess')", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code", 1) != 0


async def test_python_os_system_blocked_by_guard(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "import os; os.system('echo hi')", "language": "python"},
        make_context(str(proj_a)),
    )
    # _BLOCKED_IMPORTS regex catches "os.system" at the text level first.
    assert "error" in result or result.get("exit_code", 1) != 0


# ---------------------------------------------------------------------------
# Environment isolation
# ---------------------------------------------------------------------------


async def test_env_has_no_projects_root(sibling_projects, guarded_temp, monkeypatch):
    proj_a, _, _ = sibling_projects
    monkeypatch.setenv("PROJECTS_ROOT", str(proj_a.parent))
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "import os; print(os.environ.get('PROJECTS_ROOT'))", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert result["stdout"].strip() == "None"


# ---------------------------------------------------------------------------
# Temp dir inside project + cleanup
# ---------------------------------------------------------------------------


async def test_work_dir_cleaned_up_after_python(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    await tool.execute(
        {"code": "print('hi')", "language": "python"},
        make_context(str(proj_a)),
    )
    work_dir = proj_a / ".tmp" / "work"
    if work_dir.exists():
        remaining = list(work_dir.iterdir())
        assert remaining == [], f"work dir not cleaned up: {remaining}"


async def test_work_dir_cleaned_up_after_bash(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    await tool.execute(
        {"code": "echo hi", "language": "bash"},
        make_context(str(proj_a)),
    )
    work_dir = proj_a / ".tmp" / "work"
    if work_dir.exists():
        remaining = list(work_dir.iterdir())
        assert remaining == [], f"work dir not cleaned up: {remaining}"


# ---------------------------------------------------------------------------
# Bash mode: validation + in-project commands
# ---------------------------------------------------------------------------


async def test_bash_in_project_echo(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "echo hello", "language": "bash"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert "hello" in result["stdout"]


async def test_bash_in_project_cat(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "cat local.txt", "language": "bash"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert "local-data" in result["stdout"]


async def test_bash_cross_project_cat_rejected(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "cat ../proj-b/secret.txt", "language": "bash"},
        make_context(str(proj_a)),
    )
    assert "error" in result
    assert "proj-b" in result["error"] or "escape" in result["error"].lower() or ".." in result["error"]


async def test_bash_cross_project_redirect_rejected(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "echo hi > ../proj-b/x", "language": "bash"},
        make_context(str(proj_a)),
    )
    assert "error" in result


async def test_bash_command_substitution_allowed(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "x=$(echo hi); echo $x", "language": "bash"},
        make_context(str(proj_a)),
    )
    # Command substitution is allowed in code_executor bash (unlike shell tool).
    assert result.get("exit_code") == 0, result
    assert "hi" in result["stdout"]


async def test_bash_heredoc_not_falsely_rejected(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "cat <<EOF\nhello world\nthis is data\nEOF", "language": "bash"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert "hello world" in result["stdout"]


async def test_bash_multiline_script_in_project(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    (proj_a / "data.txt").write_text("foo\nbar\nbaz\n", encoding="utf-8")
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "wc -l data.txt | awk '{print $1}'", "language": "bash"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert "3" in result["stdout"]
