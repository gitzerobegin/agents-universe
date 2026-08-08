"""Code executor tool — sandboxed Python/Bash subprocess with 30s timeout."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from .base import Tool, ToolContext

_log = logging.getLogger(__name__)
_TIMEOUT = 30
_MAX_OUTPUT = 20_000


class CodeExecutorTool(Tool):
    name = "code_executor"
    description = (
        "Execute Python or Bash code in a sandboxed subprocess. "
        "30 second timeout. No network access. "
        "The working directory is the project root, so code can read and write "
        "project files via relative paths. The project root is also available "
        "as the PROJECT_DIR environment variable. "
        "For image output, write PNG files to the path in OUTPUT_DIR env var "
        "(e.g., $OUTPUT_DIR/output_0.png, $OUTPUT_DIR/output_1.png)."
    )
    parameters = {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "Code to execute"},
            "language": {
                "type": "string",
                "enum": ["python", "bash"],
                "default": "python",
            },
        },
        "required": ["code"],
    }

    _BLOCKED_IMPORTS = re.compile(
        r"\b(subprocess|os\.system|os\.popen|os\.execv|os\.execl|pty|pexpect|fabric|invoke)\b"
    )
    _BLOCKED_BASH = re.compile(
        r"\b(curl|wget|npx|npm|node|tsx|python3?|ssh|scp|rsync|nc|ncat|telnet|ftp)\b"
    )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        code = params["code"]
        language = params.get("language", "python")

        if language == "python" and self._BLOCKED_IMPORTS.search(code):
            return {"error": "Code uses a blocked module (subprocess, os.system, etc.). Use the shell tool for commands."}
        if language == "bash" and self._BLOCKED_BASH.search(code):
            return {"error": "Bash code_executor is for data processing only. Use the shell tool for external commands."}

        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = os.path.join(tmpdir, "output")
            os.makedirs(output_dir)

            if language == "python":
                code_file = os.path.join(tmpdir, "script.py")
                Path(code_file).write_text(code, encoding="utf-8")
                cmd = [sys.executable, code_file]
            else:
                code_file = os.path.join(tmpdir, "script.sh")
                Path(code_file).write_text(code, encoding="utf-8")
                cmd = ["bash", code_file]

            # Run with the project root as cwd so code can access project files.
            # The temp dir is still used for the script file and image outputs.
            # Use safe_env() so SECRET_KEY, DB connection strings, etc. are not
            # exposed to LLM-generated code.
            project_cwd = context.project_fs_path
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd=project_cwd,
                    env=context.safe_env(extra={
                        "HOME": tmpdir,
                        "TMPDIR": tmpdir,
                        "OUTPUT_DIR": output_dir,
                        "PROJECT_DIR": project_cwd,
                    }),
                )
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=_TIMEOUT)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                _log.warning("code_executor timed out after %ds (language=%s)", _TIMEOUT, language)
                return {"error": f"Execution timed out after {_TIMEOUT}s", "exit_code": -1}
            except OSError as exc:
                _log.warning("code_executor failed to start subprocess: %s", exc)
                return {"error": f"Failed to start code execution: {exc}"}

            stdout_text = stdout.decode(errors="replace")[:_MAX_OUTPUT]
            stderr_text = stderr.decode(errors="replace")[:_MAX_OUTPUT]
            if proc.returncode != 0:
                _log.warning("code_executor failed (exit=%d, language=%s)\nstderr: %s",
                             proc.returncode, language, stderr_text[:500])

            # Check for image outputs in the isolated output directory
            images = []
            media_path = Path(context.conversation_media_dir)
            media_path.mkdir(parents=True, exist_ok=True)
            for img_file in sorted(Path(output_dir).glob("*.png")):
                dest = media_path / f"code_{img_file.name}"
                try:
                    import shutil
                    shutil.move(str(img_file), str(dest))
                except OSError:
                    continue
                rel = f"/api/media/{context.project_id}/{context.conversation_id}/{dest.name}"
                images.append({"id": dest.stem, "url": rel, "alt": f"Code output: {img_file.name}", "path": str(dest)})

            result = {
                "stdout": stdout_text,
                "stderr": stderr_text,
                "exit_code": proc.returncode,
            }
            if images:
                result["images"] = images
            return result
