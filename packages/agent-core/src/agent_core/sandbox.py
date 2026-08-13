"""Sandbox helpers: Python subprocess guard env + shared shell command validator.

Used by the shell tool (PR-2) and later by code_executor's bash mode (PR-3).
Path containment itself lives in agent_core.paths (PR-1).
"""
from __future__ import annotations

import os
import re
import shlex
import tempfile
from pathlib import Path

from .paths import is_within

GUARD_DIR = Path(__file__).parent / "sandbox_guard"

_ROOT_ENV = "_AGENT_PROJECT_ROOT"
_BLOCK_SUBPROCESS_ENV = "_AGENT_BLOCK_SUBPROCESS"


def _guard_pythonpath(project_root: str | Path, inherited: str) -> str:
    """GUARD_DIR followed by inherited PYTHONPATH entries that stay in-project.

    The API server inherits PYTHONPATH=/app/src (framework source, outside
    every project workspace) into every tool-spawned Python. Leaving that
    entry in place is worse than dead: imports silently skip it (the guard's
    PermissionError is swallowed by the import machinery) and resolve to
    whatever wheel is installed instead — a branch checkout's tests would run
    against stale site-packages code — and tools like pip trip the guard while
    scanning sys.path. Relative entries are kept (the child's cwd is always
    inside the project), as are absolute entries inside the project; everything
    else is dropped.
    """
    parts = [str(GUARD_DIR)]
    if not inherited:
        return os.pathsep.join(parts)
    root = Path(project_root).resolve()
    for entry in inherited.split(os.pathsep):
        if not entry:
            parts.append(entry)  # interior empty entry == cwd (inside the project)
            continue
        candidate = Path(entry)
        # Treat a leading '/' (or '\') as absolute even on Windows, where
        # Path.is_absolute() only recognizes drive letters.
        if not candidate.is_absolute() and not entry.startswith(("/", "\\")):
            candidate = root / candidate  # resolve relative entries in-project
        try:
            if is_within(root, candidate):
                parts.append(entry)
        except OSError:
            continue  # unresolvable entry — fail closed
    return os.pathsep.join(parts)


def python_guard_env(project_root: str | Path, *, strict: bool = False) -> dict[str, str]:
    """Env vars that arm the sitecustomize guard in spawned Python subprocesses.

    Prepends GUARD_DIR to PYTHONPATH and sets ``_AGENT_PROJECT_ROOT``; the
    child interpreter then auto-imports ``sandbox_guard/sitecustomize.py``
    which installs the audit hook. The env is inherited by any nested Python
    the command spawns, so the guard propagates. strict=True additionally
    blocks ``import subprocess`` (used by code_executor; the shell tool stays
    non-strict so pytest plugins that need subprocess keep working). Inherited
    PYTHONPATH entries outside the project are dropped (see
    ``_guard_pythonpath``). TEMP/TMP/TMPDIR are deliberately left untouched.
    """
    env = {_ROOT_ENV: str(Path(project_root).resolve())}
    env["PYTHONPATH"] = _guard_pythonpath(project_root, os.environ.get("PYTHONPATH", ""))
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
_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# command-substitution payloads inside DATA-command args are
# executed for real — extracted for recursive validation. Single-level;
# nested substitutions keep their outer content validated via the path
# checks on the containing argument.
_SUBST_RE = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")

_GIT_SUBCOMMANDS = frozenset({
    "status", "diff", "log", "show", "add", "commit", "push", "pull", "fetch",
    "checkout", "switch", "restore", "branch", "tag", "stash", "blame",
    "rev-parse", "ls-files", "merge", "init",
    # Common workflow subcommands — all operate inside the repository; path
    # arguments still go through the per-token path validation below.
    "reset", "rm", "mv", "revert", "rebase", "clean", "cherry-pick", "cherry",
    "apply", "am", "config", "submodule", "worktree", "reflog", "rev-list",
    "describe", "shortlog", "count-objects", "ls-remote", "grep", "show-ref",
    "symbolic-ref", "for-each-ref", "ls-tree", "cat-file", "name-rev",
    "archive", "bisect", "notes", "range-diff", "remote",
})
# git options that redirect the repository/work-tree location or run arbitrary
# external commands — rejected anywhere inside a git invocation.
_GIT_FORBIDDEN_LONG = ("--git-dir", "--work-tree", "--exec-path")
# `git config` scopes that would write outside the project (~/.gitconfig, /etc).
_GIT_CONFIG_FORBIDDEN_SCOPES = frozenset({"--global", "--system"})
_NODE_EVAL_OPTS = frozenset({"-e", "--eval", "-p", "--print"})

# Commands whose arguments are all data, never file paths.
_DATA_COMMANDS = frozenset({"echo", "printf", "pwd", "tr", "true", "false"})

# Commands whose FIRST positional argument is data (a pattern/program) while
# any remaining positionals are file paths (grep <pattern> <files...>).
_FIRST_POS_DATA = frozenset({"grep", "egrep", "fgrep", "jq", "awk", "gawk", "sed"})

# Per-command options whose SEPARATE value token is data, not a path
# (e.g. `git commit -m "mentions ../x"` must not trip the path checks).
_DATA_VALUE_OPTS: dict[str, frozenset[str]] = {
    "git": frozenset({
        "-m", "-b", "-t", "-u", "--message", "--author", "--date",
        "--format", "--pretty", "--abbrev", "--depth", "-j", "--jobs",
        "--grep", "-i", "-e",
    }),
    "grep": frozenset({"-e", "--regexp", "--label"}),
    "find": frozenset({
        "-name", "-iname", "-path", "-ipath", "-regex", "-regextype", "-type",
        "-size", "-user", "-group", "-perm", "-mtime", "-mmin", "-ctime",
        "-cmin", "-atime", "-amin", "-maxdepth", "-mindepth", "-printf",
    }),
    "awk": frozenset({"-F", "-v", "--field-separator", "--assign"}),
    "gawk": frozenset({"-F", "-v", "--field-separator", "--assign"}),
    "sed": frozenset({"-e", "--expression"}),
    "cut": frozenset({"-d", "-f", "-c", "-b", "--delimiter", "--fields", "--characters", "--bytes"}),
    "sort": frozenset({"-t", "-k", "--field-separator", "--key"}),
    "head": frozenset({"-n", "-c", "--lines", "--bytes"}),
    "tail": frozenset({"-n", "-c", "--lines", "--bytes", "--pid", "-s", "--sleep-interval"}),
    "jq": frozenset({"--arg", "--argjson", "--raw-input", "--indent", "-n"}),
    "python": frozenset({"-c", "-m", "-W", "-X"}),
    "node": frozenset({"-e", "-p", "--eval", "--print"}),  # rejected by the eval scan anyway
}

# Per-command options whose separate value token IS a path to validate.
_PATH_VALUE_OPTS: dict[str, frozenset[str]] = {
    "git": frozenset({"-C", "-F", "--file"}),
    "jq": frozenset({"-f", "--from-file"}),
    "awk": frozenset({"-f"}),
    "gawk": frozenset({"-f"}),
    "sed": frozenset({"-f", "--file"}),
    "grep": frozenset({"-f", "--file"}),
    "sort": frozenset({"-o", "--output"}),
    "find": frozenset({"-newer", "-anewer", "-cnewer"}),
}


def _cmd_key(cmd_base: str) -> str:
    """Normalize a command basename for the option tables (python3.12 -> python)."""
    return "python" if _PY_RE.match(cmd_base) else cmd_base


# git -c values must be inert literals: no whitespace (core.pager='cat ../x'
# would execute via shell word-splitting), no '!' (alias.!cmd), and no shell
# metacharacters (; | & > < ` $). A real config need — user.name, core.autocrlf,
# commit.gpgsign, init.defaultBranch — is always a plain literal.
_SAFE_GIT_C_RE = re.compile(r"^[A-Za-z0-9_.-]+=[A-Za-z0-9_.:/@+=-]*$")

# Config keys whose values may legitimately contain spaces (git -c
# user.name="First Last"). These keys are inert text/booleans — git never
# executes them — so a space-containing value is safe as long as it carries
# no shell metacharacters and no escape path. Execute-prone keys (core.pager,
# alias.*, credential.helper, ...) deliberately stay off this list, so a
# quoted `git -c core.pager='cat ../x'` still falls through to rejection.
_GIT_C_SPACE_OK_KEYS = frozenset({
    "user.name", "user.email", "commit.template",
    "init.defaultbranch", "core.autocrlf", "core.eol", "core.safecrlf",
})
# Shell metacharacters that would survive shlex quote removal and make a
# space-containing -c value dangerous (word-splitting, substitution, aliases).
_GIT_C_DANGEROUS_VALUE_RE = re.compile(r"[;|&><`$!\\'\"]")


def _is_safe_git_c_value(value: str) -> bool:
    # The config VALUE (after the first '=') must not smuggle an executable
    # path: `core.pager=../evil` — git executes the pager relative to the
    # repo root, so '../evil' escapes the project . _check_simple on
    # the full "name=value" string misses it (the '..' is embedded in the
    # name segment); check the value part directly. URL-ish values
    # (remote.origin.url=https://...) keep working — they start with a
    # scheme, not '/', '~' or '..'.
    _name, _eq, val = value.partition("=")
    if not _eq:
        return False
    if _SAFE_GIT_C_RE.match(value):
        return _check_simple(val) is None
    # Whitespace values (user.name="First Last"): only for keys git never
    # executes, and only when the value is free of shell metacharacters.
    if _name.lower() in _GIT_C_SPACE_OK_KEYS and not _GIT_C_DANGEROUS_VALUE_RE.search(val):
        return _check_simple(val) is None
    return False


def has_unclosed_quote(text: str) -> bool:
    """True when shlex cannot tokenize *text* because a quote is left open.

    Used by code_executor to group physical lines into logical lines before
    validating (a quoted string may legitimately span multiple lines).
    """
    try:
        lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        list(lexer)
        return False
    except ValueError as exc:
        return "quotation" in str(exc)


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
    ``project_root`` by the caller.

    Command substitution (``$(...)`` / backticks) and variable-expanded paths
    (``$var/x``) stay banned unless *allow_substitution* is True: a nested or
    expanded value could smuggle a path out as DATA (``cat $(printf '../x')``,
    ``p=../proj-b; cat $p/x``), which token-level validation can never see.
    Leading ``VAR=value`` assignments are validated themselves (the value may
    be expanded later), so ``p=../proj-b`` is rejected even though the
    assignment touches no files. code_executor's bash mode allows substitution
    because its _BLOCKED_BASH regex strips the external commands that could
    abuse it, its env vars all point inside the project, and the raw inner
    text is still tokenized (crudely) by the checks below.

    Path checks are command-aware: quoted data strings (commit messages, grep
    patterns, ``-c`` code) are skipped via per-command option tables, while
    real path arguments (positionals of file commands, redirection targets,
    git -C values, ...) are still confined to the project — redirection
    targets may additionally live in the system temp dir.
    """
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
    temp = Path(tempfile.gettempdir()).resolve()

    # Variable names assigned earlier in this command string. Only these may
    # appear in later path arguments ($f) — their values were validated at the
    # assignment site. Host env vars ($HOME, $PATH) expand to anything.
    assigned_vars: set[str] = set()

    for segment in _split_segments(tokens):
        reason = _validate_segment(
            segment, cwd=cwd, root=root, temp=temp,
            allow_substitution=allow_substitution,
            assigned_vars=assigned_vars,
        )
        if reason:
            return reason
    return None


def _split_segments(tokens: list[str]) -> list[list[str]]:
    """Split the token stream on command separators (pipes, &&, ;, ...)."""
    segments: list[list[str]] = []
    current: list[str] = []
    for tok in tokens:
        if tok in _SEPARATORS:
            if current:
                segments.append(current)
            current = []
        else:
            current.append(tok)
    if current:
        segments.append(current)
    return segments


def _validate_segment(
    tokens: list[str], *, cwd: Path, root: Path, temp: Path,
    allow_substitution: bool, assigned_vars: set[str],
) -> str | None:
    """Validate one command segment (command + its arguments/redirections)."""
    i = 0
    # Leading VAR=value assignments are environment setup, not paths — but the
    # value may later be expanded through $VAR, so it must not be an escape
    # path itself (e.g. `p=../proj-b; cat $p/x`).
    while i < len(tokens) and _ASSIGN_RE.match(tokens[i]):
        assigned_vars.add(tokens[i].partition("=")[0])
        reason = _check_assignment(tokens[i], allow_dollar=allow_substitution)
        if reason:
            return reason
        i += 1
    if i >= len(tokens):
        return None

    cmd = tokens[i]
    reason = _check_path(cmd, cwd=cwd, root=root, allow_dollar=allow_substitution,
                         assigned_vars=assigned_vars)
    if reason:
        return reason
    cmd_base = cmd.replace("\\", "/").rsplit("/", 1)[-1]  # ./mvnw -> mvnw
    key = _cmd_key(cmd_base)
    is_awk_sed = cmd_base in ("awk", "gawk", "sed")
    is_pattern_cmd = cmd_base in ("grep", "egrep", "fgrep")
    is_jq = cmd_base == "jq"
    data_opts = _DATA_VALUE_OPTS.get(key, frozenset())
    path_opts = _PATH_VALUE_OPTS.get(key, frozenset())
    is_python = bool(_PY_RE.match(cmd_base))
    is_node = cmd_base == "node"
    is_git = cmd_base == "git"
    is_find = cmd_base == "find"
    pattern_opts: frozenset[str] = frozenset()
    if is_pattern_cmd:
        pattern_opts = frozenset({"-e", "--regexp", "-f", "--file"})
    elif is_jq:
        pattern_opts = frozenset({"-f", "--from-file"})
    i += 1

    skip_next = False        # previous option consumes the next token as data
    first_pos_seen = False   # for _FIRST_POS_DATA commands
    # For awk/sed: an expression came from -e/--expression/-f/--file, so the
    # first positional arg is a FILE OPERAND, not the program string. Without
    # this, `sed -e 's/^/x/' /etc/passwd` would scan "/etc/passwd" as the
    # (empty-checked) program and never run path validation on it — arbitrary
    # file reads.
    program_seen = False
    # For grep/egrep/fgrep/jq: the pattern/program came from an OPTION
    # (-e/--regexp/-f/--file/--from-file), so the first positional is a FILE
    # OPERAND, not data — without this `grep -e foo ../sibling/secret` read
    # outside the project .
    pattern_seen = False
    git_subcommand: str | None = None

    while i < len(tokens):
        tok = tokens[i]

        if tok in _REDIRECT_SKIP_OPS:
            i += 2  # heredoc delimiter / fd number — not a path
            continue
        if tok in _REDIRECT_PATH_OPS:
            if i + 1 >= len(tokens):
                return f"Redirection {tok!r} without a target"
            reason = _check_redirect(
                tokens[i + 1], cwd=cwd, root=root, temp=temp,
                allow_dollar=allow_substitution, assigned_vars=assigned_vars,
            )
            if reason:
                return reason
            i += 2
            continue

        if skip_next:
            skip_next = False
            i += 1
            continue

        if tok.startswith("-") and tok != "-":
            opt_name = tok.split("=", 1)[0]
            # find -exec/-execdir/-ok/-okdir execute arbitrary
            # commands via the shell. The path checks below only cover find's
            # own arguments — the executed command's args are never seen. This
            # also gates code_executor's bash mode, which does not pass
            # shell.py's _BLOCKED_PATTERNS.
            if is_find and opt_name in ("-exec", "-execdir", "-ok", "-okdir"):
                return (
                    f"find {opt_name} is not allowed: it would execute "
                    "arbitrary commands on the server"
                )
            if is_awk_sed and opt_name in _PATH_VALUE_OPTS.get(key, frozenset()):
                return (
                    f"{cmd_base} {opt_name} is not allowed: a script-file program "
                    "would bypass the program-string escape scan"
                )
            if is_awk_sed and "=" not in tok:
                # Attached option forms: shlex merges `-e'1p'` into the single
                # token `-e1p`, whose option name matches no table — the value
                # was then silently skipped and the NEXT positional was scanned
                # as an (escape-checked) program string instead of a path:
                # `sed -e'1p' /etc/passwd` read any file . Attached
                # -f/--file programs are rejected like their separated forms;
                # attached -e/--expression/--source programs are scanned for
                # escapes and set program_seen like the separated forms.
                if opt_name.startswith("-f") or opt_name.startswith("--file"):
                    return (
                        f"{cmd_base} attached {opt_name!r} is not allowed: a "
                        "script-file program would bypass the program-string "
                        "escape scan"
                    )
                for expr_opt in _EXPRESSION_VALUE_OPTS.get(key, frozenset()):
                    if opt_name.startswith(expr_opt) and len(opt_name) > len(expr_opt):
                        reason = _check_program_string(tok[len(expr_opt):], cmd_base)
                        if reason:
                            return reason
                        program_seen = True
                        break
            if is_pattern_cmd or is_jq:
                # The pattern/program comes from an option: `grep -e foo FILE`,
                # `jq -f prog.jq FILE` — the first positional is then a FILE
                # OPERAND that must pass path checks instead of being skipped
                # as data (`grep -e foo ../sibling/secret` bypassed).
                # Attached forms (-efoo, -fFILE, --regexp'foo') glue the value
                # onto the option token; separated forms are consumed by the
                # data/path option tables below.
                for pat_opt in pattern_opts:
                    if opt_name == pat_opt:
                        pattern_seen = True
                        break
                    if "=" not in tok and opt_name.startswith(pat_opt):
                        attached_val = tok[len(pat_opt):]
                        if pat_opt in ("-f", "--file", "--from-file"):
                            reason = _check_path(attached_val, cwd=cwd, root=root,
                                                 allow_dollar=allow_substitution,
                                                 assigned_vars=assigned_vars)
                            if reason:
                                return reason
                        pattern_seen = True
                        break
            # `-c` may appear as `-c name=value` or the attached `-cname=value`
            # (accepted by older git builds). The attached form splits as
            # opt_name="-cname", so a plain `== "-c"` check lets it fall into
            # the generic "=" branch whose value scan only rejects paths —
            # `git -calias.x='!cat ../sibling/.env' x` would then pass.
            # The check only applies BEFORE the subcommand: `git commit -c
            # HEAD~1`, `git grep -c foo`, `git log -c`, `git branch -c old
            # new` are the SUBCOMMAND's own options, not configs .
            if is_git and git_subcommand is None and (opt_name == "-c" or opt_name.startswith("-c")):
                # `git -c name=value` sets one config for this invocation. Most
                # values are inert literals, but alias.!/pager/filter/credential
                # values are executed via the shell — treating them as plain
                # data would let `git -c alias.x='!cat ../sibling/.env' x`
                # escape the project. Only accept plain literals.
                if tok.startswith("-c") and "=" in tok:
                    # Attached form `-ccore.autocrlf=true`: the whole suffix is
                    # the config string — splitting on the first '=' would tear
                    # the value away from its name and reject every attached
                    # form .
                    value = tok[2:]
                elif "=" in tok:
                    value = tok.split("=", 1)[1]
                elif i + 1 < len(tokens):
                    value = tokens[i + 1]
                    i += 1
                else:
                    return "git -c requires a value"
                if not _is_safe_git_c_value(value):
                    return (
                        "git -c value must be a plain literal (name=value with "
                        "no spaces, quotes or shell metacharacters); use repo "
                        "config instead"
                    )
                i += 1
                continue
            if "=" in tok:
                value = tok.split("=", 1)[1]
                if is_awk_sed and opt_name in _EXPRESSION_VALUE_OPTS.get(key, frozenset()):
                    reason = _check_program_string(value, cmd_base)
                    if reason:
                        return reason
                    program_seen = True
                elif opt_name in path_opts:
                    reason = _check_path(value, cwd=cwd, root=root,
                                         allow_dollar=allow_substitution,
                                         assigned_vars=assigned_vars)
                    if reason:
                        return reason
                elif opt_name not in data_opts:
                    if not allow_substitution and "$" in value:
                        vars_used = _dollar_vars(value)
                        if not vars_used or not all(v in assigned_vars for v in vars_used):
                            return (
                                f"Option {opt_name!r} value {value!r} uses a "
                                "variable that is not assigned in this command; "
                                "assign it first or use a literal path"
                            )
                    reason = _check_simple(value)
                    if reason:
                        return reason
            elif opt_name in path_opts:
                if i + 1 >= len(tokens):
                    return f"Option {opt_name!r} without a value"
                reason = _check_path(tokens[i + 1], cwd=cwd, root=root,
                                     allow_dollar=allow_substitution,
                                     assigned_vars=assigned_vars)
                if reason:
                    return reason
                i += 1  # consume the path value
                if is_awk_sed:
                    # awk/sed -f/--file supplies the program file — the next
                    # positional arg is a file operand (see program_seen).
                    program_seen = True
            elif is_awk_sed and opt_name in _EXPRESSION_VALUE_OPTS.get(key, frozenset()):
                if i + 1 >= len(tokens):
                    return f"Option {opt_name!r} without a value"
                reason = _check_program_string(tokens[i + 1], cmd_base)
                if reason:
                    return reason
                i += 1  # consume the program value
                program_seen = True
            elif opt_name in data_opts:
                skip_next = True
            if is_git and opt_name.startswith(_GIT_FORBIDDEN_LONG):
                return (
                    f"git option {opt_name!r} is not allowed: it would point git at "
                    "a repository outside the project"
                )
            if is_git and git_subcommand == "config" and opt_name in _GIT_CONFIG_FORBIDDEN_SCOPES:
                return f"git config {opt_name} writes outside the project; use repo-local config"
            if is_python and not opt_name.startswith("--"):
                # -S/-I/-E (incl. clusters like -IS) skip sitecustomize or
                # ignore PYTHONPATH, disarming the runtime file guard.
                if set(opt_name[1:]) & set("SIE"):
                    return (
                        f"{cmd_base} with -S/-I/-E is not allowed: it would bypass "
                        "the Python runtime file guard"
                    )
            if is_node and opt_name in _NODE_EVAL_OPTS:
                return (
                    f"node {opt_name} is not allowed; "
                    "write a script file and run it instead"
                )
            i += 1
            continue

        # --- positional token ---
        if is_git and git_subcommand is None:
            git_subcommand = tok
            reason = _check_git_subcommand(tok)
            if reason:
                return reason
            i += 1
            continue
        if is_python or is_node:
            # First positional is the script file — validated as a path.
            # Everything after it is the script's own argv (runtime guard
            # confines actual file access), so stop checking this segment.
            reason = _check_path(tok, cwd=cwd, root=root,
                                 allow_dollar=allow_substitution,
                                 assigned_vars=assigned_vars)
            if reason:
                return reason
            return None
        if cmd_base in _DATA_COMMANDS:
            # Data args are inert text — EXCEPT command substitutions, which
            # bash executes for real. echo "$(cat /etc/passwd)"
            # skipped every check (allow_substitution=True) and read host
            # files unchallenged. Recursively validate the substitution
            # payloads.
            for arg in tokens[i:]:
                if "$(" in arg or "`" in arg:
                    for inner in _SUBST_RE.findall(arg):
                        sub_cmd = inner[0] or inner[1]
                        if not sub_cmd.strip():
                            continue
                        reason = validate_command(
                            sub_cmd,
                            cwd=cwd, project_root=root,
                            allow_substitution=True,
                        )
                        if reason:
                            return f"Command substitution {sub_cmd!r}: {reason}"
            i += 1
            continue
        if cmd_base in _FIRST_POS_DATA and not first_pos_seen:
            first_pos_seen = True
            if is_awk_sed:
                if program_seen:
                    # The program came from -e/--expression/-f/--file — this
                    # positional is a FILE OPERAND and must pass path checks
                    # (e.g. `sed -e 's/^/x/' /etc/passwd`).
                    reason = _check_path(tok, cwd=cwd, root=root,
                                         allow_dollar=allow_substitution,
                                         assigned_vars=assigned_vars)
                else:
                    # The program string is skipped by the path checks — scan it
                    # for escape primitives instead (awk system()/getline, sed e).
                    reason = _check_program_string(tok, cmd_base)
            elif pattern_seen:
                # The pattern/program came from an option (-e/-f/--regexp/...)
                # — this positional is a FILE OPERAND and must pass path checks
                # (`grep -e foo ../sibling/secret`).
                reason = _check_path(tok, cwd=cwd, root=root,
                                     allow_dollar=allow_substitution,
                                     assigned_vars=assigned_vars)
            if reason:
                return reason
            i += 1
            continue
        reason = _check_path(tok, cwd=cwd, root=root,
                             allow_dollar=allow_substitution,
                             assigned_vars=assigned_vars)
        if reason:
            return reason
        i += 1

    return None


def _check_git_subcommand(subcommand: str) -> str | None:
    if subcommand not in _GIT_SUBCOMMANDS:
        return (
            f"git subcommand {subcommand!r} is not allowed. "
            f"Supported: {sorted(_GIT_SUBCOMMANDS)}"
        )
    return None


def _check_redirect(
    tok: str, *, cwd: Path, root: Path, temp: Path, allow_dollar: bool,
    assigned_vars: set[str],
) -> str | None:
    """Redirection targets must stay in the project or the system temp dir."""
    reason = _check_path(tok, cwd=cwd, root=root, allow_dollar=allow_dollar,
                         assigned_vars=assigned_vars)
    if reason is None:
        return None
    # Absolute paths inside the system temp dir (e.g. > /tmp/sorted.txt) are
    # fine — the temp dir is ephemeral and already a write root of the Python
    # runtime guard.
    if tok.startswith("/") or _DRIVE_RE.match(tok):
        try:
            if is_within(temp, Path(tok).resolve()):
                return None
        except OSError:
            pass
    return reason


def _check_assignment(tok: str, *, allow_dollar: bool) -> str | None:
    """Validate the value of a leading ``VAR=value`` assignment.

    The value may be expanded through ``$VAR`` in a later argument, so an
    escape path hidden in the value (``p=../proj-b``) must be rejected even
    though the assignment itself touches no files.  ``allow_dollar`` relaxes
    the check for code_executor's bash mode, where the environment variables
    (OUTPUT_DIR, PROJECT_DIR, HOME) all point inside the project.
    """
    value = tok.split("=", 1)[1]
    if not allow_dollar and "$" in value:
        return (
            f"Assigned value {value!r} contains variable expansion, which "
            "cannot be validated; assign a literal path instead"
        )
    return _check_simple(value)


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


# awk/gawk/sed commands whose separate-value option is a program string that
# gets scanned for escapes (sed -e '...', gawk -e/--source '...'). awk's own
# program is only ever the first positional.
_EXPRESSION_VALUE_OPTS: dict[str, frozenset[str]] = {
    "gawk": frozenset({"-e", "--source"}),
    "sed": frozenset({"-e", "--expression"}),
}

# Escape primitives inside awk/gawk/sed program strings. The program string is
# skipped by the token-level path checks (it is data, not a path), so this scan
# is the only gate between a pattern and awk system()/getline or sed's `e` —
# each of which executes arbitrary shell commands or reads/writes files outside
# the project. Deliberately narrow so legitimate programs ({print $1},
# s/foo/bar/g) pass. Double-quoted segments are masked before scanning so
# string literals an agent might legitimately print never trip the patterns.
_AWK_PROGRAM_ESCAPES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsystem\s*\("),   # executes a shell command
    re.compile(r"\bpopen\s*\("),
    re.compile(r"\|&"),             # two-way pipe — spawns a process
    re.compile(r"\bgetline\b"),     # reads arbitrary files via < "path"
)
_SED_PROGRAM_ESCAPES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsystem\s*\("),
    re.compile(r"\bpopen\s*\("),
    # sed's standalone `e` command — pipes the rest of the line to the shell
    # (address forms like `1e`, `{e}` and `e;` all match).
    re.compile(r"(?:^|[$0-9,;{} \t])e(?=[; \t}\n]|$)"),
    # s///e / y///e flag — GNU sed executes the replacement via the shell;
    # `e` must be the final flag.
    re.compile(r"[\\/|][A-Za-z]*e(?=[;\n}]|$)"),
)

# Attached file targets on sed r/w/R/W commands (`1r/etc/passwd`,
# `$w out.txt`) — the filename is glued to the command token and a whole
# token's _check_simple never sees it (verified GNU sed reads the
# attached target). Extracted and checked like any other path token.
_SED_ATTACHED_TARGET_RE = re.compile(r"(?:^|[;}\s])(?:\d+|\$)?[rwRW]\s*([^;\s}\n]+)")
# Numeric-address attached forms (`1,10w/tmp/x`, `2,5r/etc/passwd`) — the
# address digits/comma precede the command letter, which the pattern above
# (single digit or $ only) cannot consume.
_SED_ADDR_TARGET_RE = re.compile(r"(?:^|[;}\s])(?:\d+(?:,\d+)?|\$)[rwRW]\s*([^;\s}\n]+)")
# s///w / s///gw flags with the filename glued on (`s/x/y/w/tmp/out`) — GNU
# sed takes everything after the w flag as the filename. Only the / \ |
# delimiter set is covered, matching _SED_PROGRAM_ESCAPES above.
_SED_SFLAG_W_TARGET_RE = re.compile(r"s[\\/|][^\\/|\n]*[\\/|][^\\/|\n]*[\\/|](?:[A-Za-z]*w)\s*([^;\s}\n]*)")


def _check_program_string(program: str, cmd: str) -> str | None:
    """Scan an awk/gawk/sed program string for sandbox-escape primitives.

    Token-level path checks skip these quoted strings, so a pattern like
    ``awk 'system("curl ...")'`` or ``sed '1e'`` would otherwise escape the
    sandbox. Also checks filenames embedded in the program (awk string
    literals, sed's bare r/w targets) with the same absolute/tilde/dotdot
    rules as the token checks.
    """
    masked = re.sub(r'"(?:[^"\\]|\\.)*"', '""', program)
    patterns = _SED_PROGRAM_ESCAPES if cmd == "sed" else _AWK_PROGRAM_ESCAPES
    for pattern in patterns:
        if pattern.search(masked):
            return f"{cmd} program {program!r} contains an escape primitive ({pattern.pattern!r}); not allowed"
    # Filenames inside the program: awk double-quoted strings, sed's bare r/w
    # targets — reject absolute/tilde/dotdot paths like the token checks do.
    if cmd == "sed":
        try:
            lexer = shlex.shlex(program, posix=True)
            lexer.whitespace_split = True
            candidates = list(lexer)
        except ValueError:
            candidates = program.split()
        for tok in candidates[1:]:
            reason = _check_simple(tok)
            if reason:
                return f"{cmd} program {program!r}: {reason}"
        # Attached r/w/R/W targets glue onto ANY program token — including the
        # first (`1r/etc/passwd`), which the [1:] slice above deliberately
        # skips (a leading address regex like `/^$/d` must not be rejected as
        # an absolute path).
        for tok in candidates:
            for pattern in (_SED_ATTACHED_TARGET_RE, _SED_ADDR_TARGET_RE, _SED_SFLAG_W_TARGET_RE):
                for target in pattern.findall(tok):
                    reason = _check_simple(target)
                    if reason:
                        return f"{cmd} program {program!r}: {reason}"
    else:
        for m in re.finditer(r'"((?:[^"\\]|\\.)*)"', program):
            reason = _check_simple(m.group(1))
            if reason:
                return f"{cmd} program {program!r}: {reason}"
    return None


_DOLLAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")


def _dollar_vars(tok: str) -> list[str]:
    """Variable names referenced by $var / ${var} expansions in *tok*."""
    return [m.group(1) or m.group(2) for m in _DOLLAR_RE.finditer(tok)]


def _check_path(
    tok: str, *, cwd: Path, root: Path, allow_dollar: bool, assigned_vars: set[str],
) -> str | None:
    reason = _check_simple(tok)
    if reason:
        return reason
    # Non-path pseudo-arguments (stdin marker, current dir, null device).
    if tok in ("-", ".", "/dev/null"):
        return None
    if not allow_dollar and "$" in tok:
        # Only variables assigned earlier in THIS command string may appear in
        # path arguments — their values were validated at the assignment site.
        # Host env vars ($HOME, $PATH) or positional markers ($1, $@) expand
        # to anything and would defeat the token-level path checks.
        vars_used = _dollar_vars(tok)
        if not vars_used or not all(v in assigned_vars for v in vars_used):
            return (
                f"Path {tok!r} uses a variable that is not assigned in this "
                "command; assign it first (VAR=value) or use a literal path "
                "inside the project"
            )
    # bare filenames are resolved too. A symlink inside the project
    # (git checkouts materialize committed symlinks; `x -> /etc/passwd` or
    # `x -> ../../sibling/.env`) makes a bare `cat x` read OUTSIDE the
    # project — resolve() follows the link, so the is_within check catches it.
    try:
        resolved = (cwd / tok).resolve()
    except OSError:
        return f"Path {tok!r} could not be resolved; refusing to run"
    if not is_within(root, resolved):
        return f"Path {tok!r} escapes the project directory"
    return None
