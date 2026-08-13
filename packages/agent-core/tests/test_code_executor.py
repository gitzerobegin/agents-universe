"""Tests for the code_executor tool: sandboxing, path isolation, and bash validation."""
from __future__ import annotations

import importlib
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
    # Image should be moved to media dir under a server-generated name
    media_dir = proj_a / ".tmp" / "media" / "conv"
    moved = list(media_dir.glob("code_*.png"))
    assert len(moved) == 1, f"expected one moved png, got {moved}"
    assert "images" in result and result["images"][0]["url"].endswith(moved[0].name)


async def test_python_output_dir_files_delivered(sibling_projects, guarded_temp):
    """Non-image outputs move into the media dir and surface as downloadable
    file records (name, media_type, size) with a servable URL."""
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "import os; p=os.path.join(os.environ['OUTPUT_DIR'],'报告 data.csv'); open(p,'w').write('a,b\\n1,2\\n')", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    files = result.get("files", [])
    assert len(files) == 1, result
    rec = files[0]
    assert rec["name"] == "报告 data.csv"  # original name rides in the record
    assert rec["media_type"] == "text/csv"
    # size read from the moved file (avoids platform newline translation skew)
    fname = rec["url"].rsplit("/", 1)[-1]
    assert rec["size"] == (proj_a / ".tmp" / "media" / "conv" / fname).stat().st_size
    # server-generated filename must satisfy the media whitelist
    assert fname.startswith("code_") and fname.endswith(".csv")
    assert (proj_a / ".tmp" / "media" / "conv" / fname).is_file()
    # no images for a non-png output
    assert "images" not in result


async def test_python_output_dir_png_and_files_split(sibling_projects, guarded_temp):
    """PNG outputs stay images; other outputs go to files — same execution."""
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "import os; d=os.environ['OUTPUT_DIR']; open(d+'/plot.png','wb').write(b'\\x89PNG'); open(d+'/data.json','w').write('{}')", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert len(result["images"]) == 1
    assert result["images"][0]["alt"].startswith("Code output: plot.png")
    assert len(result["files"]) == 1
    assert result["files"][0]["name"] == "data.json"
    assert result["files"][0]["media_type"] == "application/json"


# ---------------------------------------------------------------------------
# Python guard: blocked imports
# ---------------------------------------------------------------------------


async def test_python_ctypes_blocked_by_guard(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    # User code naming ctypes is rejected at the text level (pandas imports
    # it internally, so the runtime guard must not block the import itself).
    result = await tool.execute(
        {"code": "import ctypes", "language": "python"},
        make_context(str(proj_a)),
    )
    assert "error" in result


async def test_python_subprocess_blocked_by_guard(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    # Naming subprocess in the code text is caught by _BLOCKED_IMPORTS regex
    # (first layer) — a plain `import subprocess` never reaches the runtime.
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "import subprocess", "language": "python"},
        make_context(str(proj_a)),
    )
    assert "error" in result


async def test_python_subprocess_popen_blocked_by_guard(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    # Dynamically constructed import (splitting the name defeats the text
    # regex) still must not escape: the strict guard denies the Popen CALL.
    result = await tool.execute(
        {"code": "m = __import__('sub' + 'process'); m.run('echo hi', shell=True)",
         "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code", 1) != 0
    assert "agent-guard" in result["stderr"]


async def test_python_subprocess_import_allowed(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    # matplotlib/pandas import subprocess internally (font probing, IO);
    # blocking the import broke both, so it must stay allowed.
    result = await tool.execute(
        {"code": "m = __import__('sub' + 'process'); print('ok')",
         "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result


@pytest.mark.skipif(
    importlib.util.find_spec("matplotlib") is None,
    reason="matplotlib not installed",
)
async def test_python_matplotlib_import_works(sibling_projects, guarded_temp):
    """Regression: the strict guard used to block matplotlib (it imports
    subprocess); it must keep working for plotting in code_executor."""
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "import matplotlib", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result.get("stderr", result)


@pytest.mark.skipif(
    importlib.util.find_spec("pandas") is None,
    reason="pandas not installed",
)
async def test_python_pandas_import_works(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "import pandas", "language": "python"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result.get("stderr", result)


async def test_scratch_dir_creation_failure_returns_error(
    sibling_projects, guarded_temp, monkeypatch,
):
    """A read-only/blocked scratch dir must return an error dict, not crash."""
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()

    def _boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "mkdir", _boom)
    result = await tool.execute(
        {"code": "print(1)", "language": "python"},
        make_context(str(proj_a)),
    )
    assert "error" in result
    assert "scratch" in result["error"]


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


async def test_bash_heredoc_space_before_delim(sibling_projects, guarded_temp):
    """`cat << EOF` (whitespace between << and the delimiter) is valid bash
    and must enter heredoc mode, not be validated as commands."""
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "cat << EOF\nhello spaced\nEOF", "language": "bash"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert "hello spaced" in result["stdout"]


async def test_bash_heredoc_quoted_delim_literal_substitution(sibling_projects, guarded_temp):
    """A quoted delimiter (<<'EOF') makes the body literal — $(...) inside is
    text, not an executable substitution to reject."""
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "cat <<'EOF'\nliteral $(cat ../proj-b/secret.txt) text\nEOF", "language": "bash"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert "literal $(cat ../proj-b/secret.txt) text" in result["stdout"]


async def test_bash_heredoc_unquoted_substitution_rejected(sibling_projects, guarded_temp):
    """An unquoted heredoc body runs $(...) for real — it must be validated
    and a cross-project read rejected."""
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "cat <<EOF\n$(cat ../proj-b/secret.txt)\nEOF", "language": "bash"},
        make_context(str(proj_a)),
    )
    assert "error" in result


async def test_bash_heredoc_marker_inside_quotes_not_heredoc(sibling_projects, guarded_temp):
    """`echo "x <<EOF"` must not open heredoc mode — following lines stay
    validated as real commands."""
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": 'echo "x <<EOF"\ncat ../proj-b/secret.txt', "language": "bash"},
        make_context(str(proj_a)),
    )
    assert "error" in result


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


async def test_bash_multiline_quoted_string(sibling_projects, guarded_temp):
    """A quoted string spanning physical lines is valid bash and must not be
    rejected by the per-line validator."""
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": 'echo "line one\nline two"', "language": "bash"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert "line one" in result["stdout"] and "line two" in result["stdout"]


async def test_bash_unclosed_quote_still_rejected(sibling_projects, guarded_temp):
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": 'echo "never closed', "language": "bash"},
        make_context(str(proj_a)),
    )
    assert "error" in result


async def test_bash_slash_data_args_allowed(sibling_projects, guarded_temp):
    """awk/cut/tr separators and patterns are data, not paths."""
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "echo 'a/b/c' | awk -F '/' '{print $2}'", "language": "bash"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert result["stdout"].strip() == "b"


async def test_bash_bare_cat_does_not_swallow_script(sibling_projects, guarded_temp):
    """Scripts run from a FILE with DEVNULL stdin: a bare `cat` gets EOF
    instead of consuming the remaining script lines (bash -s regression)."""
    proj_a, _, _ = sibling_projects
    tool = CodeExecutorTool()
    result = await tool.execute(
        {"code": "cat\necho after", "language": "bash"},
        make_context(str(proj_a)),
    )
    assert result.get("exit_code") == 0, result
    assert "after" in result["stdout"]


def test_bash_validate_allows_temp_redirect(tmp_path):
    import tempfile

    target = Path(tempfile.gettempdir()) / "ce-redirect-test.log"
    assert CodeExecutorTool._validate_bash(f"echo hi > {target.as_posix()}", tmp_path) is None


def test_bash_validate_denies_project_escape_redirect(tmp_path):
    proj = tmp_path / "proj-a"
    proj.mkdir()
    assert CodeExecutorTool._validate_bash("echo hi > ../other/x", proj) is not None
