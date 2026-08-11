"""Sandbox helpers: Python subprocess guard env + shared shell command validator.

Used by the shell tool (PR-2) and later by code_executor's bash mode (PR-3).
Path containment itself lives in agent_core.paths (PR-1).
"""
from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

from .paths import is_within

GUARD_DIR = Path(__file__).parent / "sandbox_guard"

_ROOT_ENV = "_AGENT_PROJECT_ROOT"
_BLOCK_SUBPROCESS_ENV = "_AGENT_BLOCK_SUBPROCESS"


def python_guard_env(project_root: str | Path, *, strict: bool = False) -> dict[str, str]:
    """Env vars that arm the sitecustomize guard in spawned Python subprocesses.

    Prepends GUARD_DIR to PYTHONPATH (preserving any inherited value) and sets
    ``_AGENT_PROJECT_ROOT``; the child interpreter then auto-imports
    ``sandbox_guard/sitecustomize.py`` which installs the audit hook. The env
    is inherited by any nested Python the command spawns, so the guard
    propagates. strict=True additionally blocks ``import subprocess`` (used by
    code_executor; the shell tool stays non-strict so pytest plugins that need
    subprocess keep working). TEMP/TMP/TMPDIR are deliberately left untouched.
    """
    env = {_ROOT_ENV: str(Path(project_root).resolve())}
    existing = os.environ.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(GUARD_DIR) + (os.pathsep + existing if existing else "")
    if strict:
        env[_BLOCK_SUBPROCESS_ENV] = "1"
    return env


# ---------------------------------------------------------------------------
# Shared command validator
# ---------------------------------------------------------------------------

# shlex punctuation tokens that separate commands inside one command string.
_SEPARATORS = frozenset({"&&", "||", ";;", ";", "|", "&", "(", ")"})

# Redirections whose following token is a file path that must be validated.
_REDIRECT_PATH_OPS = frozenset({">", ">>", "&>", "<"})
# Redirections whose following token is NOT a path (heredoc delimiter, fd number).
_REDIRECT_SKIP_OPS = frozenset({"<<", "<<<", ">&", "<&"})

_DRIVE_RE = re.compile(r"^[a-zA-Z]:")
_PY_RE = re.compile(r"^python3?(?:\.\d+)?$")
_SEP_RE = re.compile(r"[\\/]")

_GIT_SUBCOMMANDS = frozenset({
    "status", "diff", "log", "show", "add", "commit", "push", "pull", "fetch",
    "checkout", "switch", "restore", "branch", "tag", "stash", "blame",
    "rev-parse", "ls-files", "merge", "init",
})
# git options that redirect the repository/work-tree location or run arbitrary
# commands — rejected anywhere inside a git invocation.
_GIT_FORBIDDEN_LONG = ("--git-dir", "--work-tree", "--exec-path")
# `git remote` is read-only inspection only.
_GIT_REMOTE_ALLOWED = frozenset({"get-url", "-v", "--verbose"})
_NODE_EVAL_OPTS = frozenset({"-e", "--eval", "-p", "--print"})


def validate_command(
    command: str,
    *,
    cwd: Path,
    project_root: Path,
    allow_substitution: bool = False,
) -> str | None:
    """Validate a shell command token-by-token. Returns None to allow, else the reason.

    Validation-only: the original command string is still what gets executed,
    so a parse failure fails closed.  ``cwd`` must already be resolved inside
    ``project_root`` by the caller.  When *allow_substitution* is True command
    substitution (``$(...)`` / backticks) is permitted - used by code_executor's
    bash mode where data-processing scripts commonly rely on it.
    """
    # Command substitution would let a nested command smuggle paths past the
    # token checks below. Checked on the raw string because shlex splits
    # "()" into separate punctuation tokens.
    if not allow_substitution and ("$(" in command or "`" in command):
        return "Command substitution ($(...) or backticks) is not allowed"

    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError as exc:
        return f"Command could not be parsed safely ({exc}); refusing to run"

    cwd = Path(cwd).resolve()
    root = Path(project_root).resolve()

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in _REDIRECT_SKIP_OPS:
            i += 2  # heredoc delimiter / fd number — not a path
            continue
        if tok in _REDIRECT_PATH_OPS:
            if i + 1 >= len(tokens):
                return f"Redirection {tok!r} without a target"
            reason = _check_token(tokens[i + 1], cwd=cwd, root=root)
            if reason:
                return reason
            i += 2
            continue
        reason = _check_token(tok, cwd=cwd, root=root)
        if reason:
            return reason
        i += 1

    for scan in (_scan_python, _scan_node, _scan_git):
        reason = scan(tokens)
        if reason:
            return reason
    return None


def _check_token(tok: str, *, cwd: Path, root: Path) -> str | None:
    """Generic path-safety rules applied to every token."""
    if tok in ("-", ".", "/dev/null"):
        return None
    if tok.startswith("-"):
        # Option token: only "--opt=value" can smuggle a path; check the value.
        if "=" in tok:
            return _check_simple(tok.split("=", 1)[1])
        return None
    return _check_path(tok, cwd=cwd, root=root)


def _check_simple(value: str) -> str | None:
    """Absolute/tilde paths and '..' segments are never allowed."""
    if value in ("", "-", ".", "/dev/null"):
        return None
    if value.startswith("/") or value.startswith("~"):
        return (
            f"Absolute path {value!r} is not allowed. "
            "Use paths relative to the project directory."
        )
    if any(seg == ".." for seg in _SEP_RE.split(value)):
        return f"'..' path segments are not allowed (in {value!r}); stay inside the project directory"
    return None


def _check_path(tok: str, *, cwd: Path, root: Path) -> str | None:
    reason = _check_simple(tok)
    if reason:
        return reason
    # Plain filenames without separators resolve inside cwd (already confined).
    if "/" in tok or "\\" in tok or _DRIVE_RE.match(tok):
        try:
            resolved = (cwd / tok).resolve()
        except OSError:
            return f"Path {tok!r} could not be resolved; refusing to run"
        if not is_within(root, resolved):
            return f"Path {tok!r} escapes the project directory"
    return None


def _args_until_separator(tokens: list[str], start: int) -> list[str]:
    out: list[str] = []
    for tok in tokens[start:]:
        if tok in _SEPARATORS:
            break
        out.append(tok)
    return out


def _scan_python(tokens: list[str]) -> str | None:
    """Reject -S/-I/-E (incl. clusters like -IS): they skip sitecustomize or
    ignore PYTHONPATH, which would disarm the runtime file guard."""
    for idx, tok in enumerate(tokens):
        if not _PY_RE.match(tok):
            continue
        for opt in _args_until_separator(tokens, idx + 1):
            if opt.startswith("-") and not opt.startswith("--"):
                if set(opt[1:]) & set("SIE"):
                    return (
                        f"{tok} with -S/-I/-E is not allowed: it would bypass "
                        "the Python runtime file guard"
                    )
    return None


def _scan_node(tokens: list[str]) -> str | None:
    """Reject inline eval; script files and the test/build runners are unaffected."""
    for idx, tok in enumerate(tokens):
        if tok != "node":
            continue
        for opt in _args_until_separator(tokens, idx + 1):
            if not opt.startswith("-"):
                break  # script name reached — options for the script, not node
            if opt.split("=", 1)[0] in _NODE_EVAL_OPTS:
                return (
                    f"node {opt.split('=', 1)[0]} is not allowed; "
                    "write a script file and run it instead"
                )
    return None


def _scan_git(tokens: list[str]) -> str | None:
    for idx, tok in enumerate(tokens):
        if tok != "git":
            continue
        args = _args_until_separator(tokens, idx + 1)
        subcommand: str | None = None
        sub_idx = -1
        for j, arg in enumerate(args):
            if arg in ("-C", "-c") or arg.startswith(_GIT_FORBIDDEN_LONG):
                return (
                    f"git option {arg!r} is not allowed: it would point git at "
                    "a repository outside the project"
                )
            if subcommand is None and not arg.startswith("-"):
                subcommand = arg
                sub_idx = j
        if subcommand is None:
            continue  # bare git / git --version / git --help
        if subcommand == "remote":
            rest = args[sub_idx + 1:]
            if rest and rest[0] not in _GIT_REMOTE_ALLOWED:
                return f"git remote supports only read-only inspection ({sorted(_GIT_REMOTE_ALLOWED)})"
        elif subcommand not in _GIT_SUBCOMMANDS:
            return (
                f"git subcommand {subcommand!r} is not allowed. "
                f"Supported: {sorted(_GIT_SUBCOMMANDS)} plus read-only 'git remote'"
            )
    return None
