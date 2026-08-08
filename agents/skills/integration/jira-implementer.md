---
slug: "integration/jira-implementer"
description: "End-to-end Jira-to-PR: read a Jira card, clone/update target repos, implement code changes, commit, push, and open pull requests"
---

# Skill: Jira Implementer

## Triggers

- The user provides a Jira key and asks to implement, develop, or work on the card.
- The orchestration flow enters the `implement-issue` stage.

## Scope

This skill handles one Jira card at a time. A single card may touch multiple repositories (e.g. a separate frontend repo and backend repo). Each repository gets its own feature branch and its own PR.

## Execution Steps

### Step 1: Load Jira Requirements

Read `agents/skills/integration/jira-analyzer.md` and follow it to extract:

- `summary` — one-line description of what to build
- `acceptanceCriteria` — list of testable conditions
- `apis` — REST or GraphQL endpoints involved
- `affectedModules` — which modules/components are impacted
- `repositories` — which repos are involved (frontend, backend, or both); derive from Jira description, labels, components, or project knowledge `knowledge/environment`

If the Jira description alone cannot determine the target repositories, read `knowledge/environment` or ask the user before proceeding.

### Step 2: Clean Gate, Main Baseline, and Feature Branch

For each repository identified in Step 1, perform the following in order, before reading or writing implementation files:

1. Run a **clean gate** with `git_repo(operation="status", repository="<owner/repo>")`. Stop for any uncommitted, staged, untracked, or otherwise unexpected change. Do not overwrite or clean user changes; ask the user how to proceed.
2. Prepare the feature branch with `git_repo(operation="branch_prepare", repository="<repo>", branch="feature/{JIRA}")`. This tool fetches latest `main`, creates or reuses the feature branch, and handles the fast-forward update automatically. A non-fast-forward result is a blocker; do not rebase or force-update `main`.
3. The branch name must be exactly `feature/{JIRA}` (for example, `feature/PROJ-456`). Never use a branch name based on a user name.

Repositories are stored at `{project_workspace}/repos/<repo-name>/` and are reused across tasks. The clean gate must pass again before any checkout or pull if the repository was already present.

### Step 3: Read Existing Code

Read `agents/skills/integration/git-repo-reader.md` and use it to:

- Locate the files most likely to be changed based on the affected modules and APIs
- Understand existing patterns: naming conventions, error handling style, test structure
- Identify any directly related tests that will need updating

Focus on the direct control path, not just entry points.

### Step 4: Confirm Implementation Plan (Required)

After the clean gate and before writing any code, use `user_confirm` to present:

- **Repositories involved**: list each repo and its role (frontend / backend)
- **Files to modify**: concrete file paths relative to each repo root
- **Implementation approach**: 2–4 sentences describing the logic change
- **AC coverage**: which acceptance criteria each change addresses

**If the user does not confirm, stop. Do not write any code.**

### Step 5: Implement on `feature/{JIRA}`

The feature branch was already prepared in Step 2 via `git_repo(operation="branch_prepare")`. Verify the current branch with `git_repo(operation="status", repository="<repo>")` before writing code. The exact branch format is `feature/{JIRA}` (for example, `feature/PROJ-456`).

### Step 6: Implement Code Changes

Use the `filesystem` tool to read and write files under `repos/<repo-name>/`.

Follow the existing patterns found in Step 3:
- Match the naming conventions, import style, and error handling in the surrounding code
- Do not modify `node_modules/`, `.env`, `*.lock`, or generated files
- Do not add comments that only describe *what* the code does; only add a comment when the *why* is non-obvious

For each file changed, keep a running list: `{repo} → {file path} → {what changed}`.

### Step 7: First Test and Exact-Path Commit

1. Run the first applicable test after implementation. Record the exact command and result. Database and Redis setup failures may be marked `environment-blocked` and must not prevent continuing to the PR when the test itself cannot run; disclose the dependency and skipped coverage. Compilation failures, assertion failures, and unknown failures are blocking failures.
2. Stage only the intended files and commit with an exact path list, not a blanket `git add -A`:
   ```json
   git_repo(operation="commit", repository="<repo>", paths=["path/to/file.py", "path/to/test_file.py"], message="<JIRA-KEY>: <concise imperative description>")
   ```
3. Place the mandatory `user_confirm` immediately adjacent to the commit operation: confirm the exact commit paths and message before committing, then commit only after confirmation. Never commit unrelated user changes.

Commit message format: `<JIRA-KEY>: <imperative verb> <what changed>`, e.g. `PROJ-456: add validation on import endpoint`.

### Step 8: Final Synchronization, Push, and Open Pull Request

Before opening a PR, for each repository:

1. Synchronize the feature branch with `git_repo(operation="sync_branch", repository="<repo>", branch="feature/{JIRA}")`. This tool fetches `origin/main` and `origin/feature/{JIRA}`, merges them, and reports conflicts explicitly. Resolve conflicts manually if reported, then re-run sync.
2. Run the final applicable test suite. Apply the same failure classification: database/Redis dependency failures are `environment-blocked` and may proceed only with disclosure; compilation, assertion, and unknown failures block the PR.
3. Push with `git_repo(operation="push", repository="<repo>", branch="feature/{JIRA}")`. Never use `--force`, `--force-with-lease`, or rebase. If push is rejected, run sync_branch again and retry.

For each repository, call:

```json
github(
  operation="create_pr",
  repository="<owner/repo>",
  title="<JIRA-KEY> <summary>",
  head_branch="feature/<JIRA-KEY>",
  base_branch="main",
  body="<PR body — see format below>",
  draft=false
)
```

**PR body format:**

```markdown
## Summary
<2–3 sentences describing the change>

## Acceptance Criteria
- [ ] <AC item 1>
- [ ] <AC item 2>
...

## Changed Files
| File | Change |
|---|---|
| `path/to/file.ts` | Added validation logic |

Jira: <JIRA-KEY>
```

### Step 9: Report Results

Output a summary covering:

1. **PRs created** — for each repo: PR number, URL, title, head branch
2. **Files changed** — repo → file list
3. **AC coverage** — each AC item and which file/function addresses it
4. **Skipped items** — any AC that could not be implemented and why

## Guardrails

- `user_confirm` in Step 4 is mandatory before implementation, and a second confirmation must be immediately adjacent to the exact-path commit.
- Branch names must be exactly `feature/{JIRA}`.
- The clean gate must pass before checkout/pull; never overwrite existing user changes.
- Never force push, force-with-lease push, or rebase `main` or a shared branch.
- Do not approve or merge the PR.
- Never modify `node_modules/`, `.env`, `*.lock`, or auto-generated files.
- Do not push a branch with zero commits.
- Do not call `github(operation="create_pr")` if the push failed.
- If the Jira card cannot be mapped to a concrete repository, ask the user rather than guessing.
- **Never call `git credential-manager` or try to extract tokens manually via shell.** Authentication is handled automatically by the `git_repo` and `github` tools. Token retrieval via shell will hang and time out on Windows.
- **Never write temp files to `/tmp/`.** On Windows the path may not exist. If a temp file is needed, write it inside `.tmp/work/` using the `filesystem` tool.

## Error Handling

- A dirty clean gate, non-fast-forward main update, conflict that cannot be resolved safely, compilation failure, assertion failure, or unknown test failure blocks the repository and must be reported.
- Database or Redis dependency setup failures may be reported as `environment-blocked`; continue to PR only after recording the affected test and disclosing the limitation.
- If an ordinary push is rejected, stop; never force push or rebase to make it pass.
- If push or PR creation returns `403` (`Permission denied` / `Resource not accessible by personal access token`), the configured Git token lacks write permission. **Do not retry** — report this and tell the user how to fix it: GitHub → Settings → Developer settings → Personal access tokens. For a classic token, generate one with the `repo` scope checked. For a fine-grained token, select the target repository and grant **Contents: Read and write** plus **Pull requests: Read and write**. The account must also be a Write-or-above collaborator on the repository. After regenerating, the user updates the token in Settings → Integrations → Git (service key `git`) and then the flow can be retried. Never ask the user to paste the token into chat or knowledge — it lives only in Settings → Integrations.
- If the GitHub API returns 422 on `create_pr`, the GitHub tool queries open PRs by exact `owner:head` and `base`; return `already_exists` only for one match, otherwise return an explicit error.
- If any step fails for one repository, continue with the other repositories where safe and report the failure clearly at the end.
- Do not approve or merge any PR.
