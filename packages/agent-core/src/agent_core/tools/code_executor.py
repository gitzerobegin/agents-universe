"""Code executor tool - sandboxed Python/Bash subprocess with 30s timeout.

Python code runs under a file-access audit-hook guard (agent_core.sandbox_guard)
that restricts reads/writes to the project directory.  Bash code is validated
line-by-line against the same path rules as the shell tool.  The working
directory and scratch files live inside the project (.tmp/work/) so the guard
covers them; no TEMP/TMP/TMPDIR injection.
"""
from __future__ import annotations

import asyncio
import logging
import re
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any

from ..sandbox import has_unclosed_quote, python_guard_env, validate_command
from .base import Tool, ToolContext

_log = logging.getLogger(__name__)
_TIMEOUT = 30
_MAX_OUTPUT = 20_000

# Bash control-structure keywords whose lines are skipped during validation.
_BASH_CONTROL = frozenset({
    "if", "then", "else", "elif", "fi", "for", "do", "done",
    "while", "until", "case", "esac", "function", "select", "in",
    "{", "}", "!",
})
_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_HEREDOC_RE = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?")


class CodeExecutorTool(Tool):
    name = "code_executor"
    prompt_hint = (
        "For computation or data processing that needs real code. Sandboxed: no network, "
        "30s timeout, file access confined to the project workspace — do not use it to "
        "reach URLs or the host system."
    )
    description = (
        "Execute Python or Bash code in a sandboxed subprocess. "
        "30 second timeout. No network access. "
        "Python code runs under a file-access guard that restricts reads/writes to "
        "the project directory; cross-project access via ../ or absolute paths is blocked. "
        "The working directory is the project root, available as the PROJECT_DIR env var. "
        "For image output, write PNG files to OUTPUT_DIR env var "
        "(e.g., $OUTPUT_DIR/output_0.png, $OUTPUT_DIR/output_1.png). "
        "Bash mode is for in-project data processing; use the shell tool for external commands."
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

    # ctypes is on the text blocklist (not the runtime import blocklist —
    # pandas imports it internally); user code naming it explicitly is
    # rejected, while library imports keep working.
    _BLOCKED_IMPORTS = re.compile(
        r"\b(subprocess|os\.system|os\.popen|os\.execv|os\.execl|pty|ctypes|_ctypes|pexpect|fabric|invoke)\b"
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

        project_cwd = Path(context.project_fs_path)

        # Validate bash code for path escapes before spawning.  Command
        # substitution is allowed here (unlike the shell tool) because it is
        # common in data-processing snippets and _BLOCKED_BASH already strips
        # the external commands that could abuse it.
        if language == "bash":
            reason = self._validate_bash(code, project_cwd)
            if reason:
                return {"error": reason}

        # Scratch directory inside the project (.tmp/work/) so the Python
        # file-access guard covers script files and image outputs.  Cleaned up
        # in finally.  No TEMP/TMP/TMPDIR injection - the user explicitly
        # requested the temp dir stay inside the project.
        work_dir = project_cwd / ".tmp" / "work" / f"code-{uuid.uuid4().hex[:8]}"
        try:
            work_dir.mkdir(parents=True, exist_ok=True)
            output_dir = work_dir / "output"
            output_dir.mkdir(exist_ok=True)

            if language == "python":
                code_file = work_dir / "script.py"
                code_file.write_text(code, encoding="utf-8")
                cmd = [sys.executable, str(code_file)]
            else:
                # Bash runs from a script FILE (not `bash -s` via stdin) so the
                # script's own stdin stays free: a bare `cat`/`read` gets EOF
                # instead of swallowing the remaining script lines.  The path
                # is relative to the cwd (project root) so it works identically
                # in Linux bash, Git Bash, and WSL — no drive-letter mapping.
                code_file = work_dir / "script.sh"
                code_file.write_text(code, encoding="utf-8")
                cmd = ["bash", code_file.relative_to(project_cwd).as_posix()]

            # safe_env() strips SECRET_KEY, DB connection strings, etc.
            # python_guard_env arms the sitecustomize audit hook in the child
            # (strict=True denies subprocess.Popen calls, matching the
            # _BLOCKED_PYTHON regex above as a second layer; subprocess import
            # stays allowed so matplotlib/pandas keep working).
            extra: dict[str, str] = {
                "HOME": str(work_dir),
                "OUTPUT_DIR": str(output_dir),
                "PROJECT_DIR": str(project_cwd),
            }
            if language == "python":
                extra.update(python_guard_env(project_cwd, strict=True))

            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    # DEVNULL stdin: scripts reading stdin get a clean EOF,
                    # matching "run a script file" semantics.
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd=str(project_cwd),
                    env=context.safe_env(extra=extra),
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
            images: list[dict[str, str]] = []
            media_path = Path(context.conversation_media_dir)
            media_path.mkdir(parents=True, exist_ok=True)
            for img_file in sorted(output_dir.glob("*.png")):
                dest = media_path / f"code_{img_file.name}"
                try:
                    shutil.move(str(img_file), str(dest))
                except OSError:
                    continue
                rel = f"/api/media/{context.project_id}/{context.conversation_id}/{dest.name}"
                images.append({"id": dest.stem, "url": rel, "alt": f"Code output: {img_file.name}", "path": str(dest)})

            result: dict[str, Any] = {
                "stdout": stdout_text,
                "stderr": stderr_text,
                "exit_code": proc.returncode,
            }
            if images:
                result["images"] = images
            return result
        except OSError as exc:
            return {"error": f"Failed to create scratch directory inside the project: {exc}"}
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    # ------------------------------------------------------------------
    # Bash validation
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_bash(code: str, project_root: Path) -> str | None:
        """Best-effort line-by-line path-escape check for bash scripts.

        Skips comments, control-structure keywords, variable assignments, and
        heredoc bodies.  Physical lines whose quotes don't close are joined
        with the following lines first — a quoted string may legitimately
        span multiple lines.  Command substitution is allowed (the
        _BLOCKED_BASH regex already strips external commands that could abuse
        it); the remaining path tokens are checked by validate_command.
        """
        in_heredoc = False
        heredoc_delim: str | None = None
        buffer = ""
        buffer_start = 0
        for line_num, line in enumerate(code.splitlines(), 1):
            if in_heredoc:
                if line.strip() == heredoc_delim:
                    in_heredoc = False
                    heredoc_delim = None
                continue
            candidate = f"{buffer}\n{line}" if buffer else line
            if not buffer:
                buffer_start = line_num
            stripped = candidate.strip()
            if not stripped or stripped.startswith("#"):
                buffer = ""
                continue
            if has_unclosed_quote(candidate):
                # Multi-line quoted string — accumulate and retry with the
                # next physical line before validating.
                buffer = candidate
                continue
            buffer = ""
            # Detect heredoc start to skip body lines on subsequent iterations.
            m = _HEREDOC_RE.search(stripped)
            if m:
                heredoc_delim = m.group(1)
                in_heredoc = True
            first_word = stripped.split()[0].rstrip(";")
            if first_word in _BASH_CONTROL:
                continue
            if _ASSIGN_RE.match(stripped):
                continue
            reason = validate_command(
                stripped,
                cwd=project_root,
                project_root=project_root,
                allow_substitution=True,
            )
            if reason:
                return f"Line {buffer_start}: {reason}\n  -> {stripped}"
        if buffer:
            return f"Line {buffer_start}: command could not be parsed safely (unclosed quotation)\n  -> {buffer.strip()}"
        return None
