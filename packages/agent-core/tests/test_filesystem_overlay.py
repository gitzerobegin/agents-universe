"""Filesystem tool overlay semantics for agents/ and workflows/ paths."""
from __future__ import annotations

from pathlib import Path

from agent_core.tools.base import ToolContext
from agent_core.tools.filesystem import FilesystemTool


def _ctx(project_root: Path, framework_root: Path) -> ToolContext:
    return ToolContext(
        project_id="p1",
        project_fs_path=str(project_root),
        conversation_id="c1",
        user_id="u1",
        framework_root=str(framework_root),
    )


def _mkdir(*parts: Path) -> None:
    for part in parts:
        part.mkdir(parents=True, exist_ok=True)


async def test_write_agents_goes_to_workspace(tmp_path):
    proj = tmp_path / "proj"
    fw = tmp_path / "fw"
    _mkdir(proj, fw)
    tool = FilesystemTool()

    result = await tool.execute(
        {"operation": "write_file", "path": "agents/foo.agent.md", "content": "hello"},
        _ctx(proj, fw),
    )

    assert result.get("success") is True
    assert (proj / "agents" / "foo.agent.md").read_text(encoding="utf-8") == "hello"
    assert not (fw / "agents" / "foo.agent.md").exists()


async def test_read_workflows_workspace_shadows_framework(tmp_path):
    proj = tmp_path / "proj"
    fw = tmp_path / "fw"
    _mkdir(proj / "workflows", fw / "workflows")
    (proj / "workflows" / "x.workflow.md").write_text("PROJECT WORKFLOW", encoding="utf-8")
    (fw / "workflows" / "x.workflow.md").write_text("FRAMEWORK WORKFLOW", encoding="utf-8")
    tool = FilesystemTool()

    result = await tool.execute(
        {"operation": "read_file", "path": "workflows/x.workflow.md"},
        _ctx(proj, fw),
    )
    assert result["content"] == "PROJECT WORKFLOW"


async def test_read_agents_falls_back_to_framework_when_workspace_missing(tmp_path):
    proj = tmp_path / "proj"
    fw = tmp_path / "fw"
    _mkdir(proj, fw / "agents")
    (fw / "agents" / "global.agent.md").write_text("FRAMEWORK AGENT", encoding="utf-8")
    tool = FilesystemTool()

    result = await tool.execute(
        {"operation": "read_file", "path": "agents/global.agent.md"},
        _ctx(proj, fw),
    )
    assert result["content"] == "FRAMEWORK AGENT"


async def test_delete_workflow_removes_workspace_copy_only(tmp_path):
    proj = tmp_path / "proj"
    fw = tmp_path / "fw"
    _mkdir(proj / "workflows", fw / "workflows")
    (proj / "workflows" / "y.workflow.md").write_text("PROJECT", encoding="utf-8")
    (fw / "workflows" / "y.workflow.md").write_text("FRAMEWORK", encoding="utf-8")
    tool = FilesystemTool()

    result = await tool.execute({"operation": "delete_file", "path": "workflows/y.workflow.md"}, _ctx(proj, fw))
    assert result.get("success") is True
    assert not (proj / "workflows" / "y.workflow.md").exists()
    assert (fw / "workflows" / "y.workflow.md").read_text(encoding="utf-8") == "FRAMEWORK"


async def test_template_write_still_rejected(tmp_path):
    proj = tmp_path / "proj"
    fw = tmp_path / "fw"
    _mkdir(proj, fw / "knowledge" / "_template")
    tool = FilesystemTool()

    result = await tool.execute(
        {"operation": "write_file", "path": "knowledge/_template/ctx.md", "content": "x"},
        _ctx(proj, fw),
    )
    assert "read-only" in result.get("error", "")


async def test_path_traversal_rejected(tmp_path):
    proj = tmp_path / "proj"
    fw = tmp_path / "fw"
    _mkdir(proj, fw)
    tool = FilesystemTool()

    result = await tool.execute(
        {"operation": "read_file", "path": "../outside.txt"},
        _ctx(proj, fw),
    )
    assert "Access denied" in result.get("error", "")
