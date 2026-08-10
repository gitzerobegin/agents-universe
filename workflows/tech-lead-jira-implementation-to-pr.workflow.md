---
slug: "tech-lead-jira-implementation-to-pr"
description: "Tech Lead workflow for implementing a Jira issue through a clean Git baseline, tested feature branch, and pull request"
agent: "tech-lead"
triggers:
  - "implement Jira issue"
  - "develop Jira card"
  - "Jira implementation to PR"
tools:
  - git_repo
  - filesystem
  - user_confirm
  - github
---

# Tech Lead Jira Implementation to PR

Use this workflow when the Tech Lead implements a Jira issue and delivers a pull request. Follow the sequence exactly for every target repository.

## 1. Requirements and repository scope

1. Load `agents/skills/integration/jira-analyzer.md` and identify the Jira summary, acceptance criteria, affected modules, and repositories.
2. If a repository cannot be determined, ask the user; do not guess.
3. For an existing checkout, run the clean gate before any checkout, pull, or file operation. Stop on staged, unstaged, untracked, or unexpected changes; never overwrite user work.

## 2. Clean baseline and feature branch

For each repository, in this order:

1. Run `git_repo(operation="status", repository="<owner/repo>")` as the clean gate.
2. Prepare the feature branch with `git_repo(operation="branch_prepare", repository="<owner/repo>", branch="feature/{JIRA}")`. This tool fetches latest `main`, creates or reuses the feature branch, and fast-forwards automatically. A non-fast-forward result blocks the repository.

Never use a user-name branch. Never force-update `main`.

## 3. Plan confirmation and implementation

1. Read the direct control path and existing test patterns.
2. Call `user_confirm` before writing code with repositories, exact paths, approach, and acceptance-criteria coverage.
3. Implement only the confirmed scope on `feature/{JIRA}`. Do not modify generated files, secrets, lockfiles, or unrelated user changes.

## 4. First test and exact-path commit

1. Run the first applicable test immediately after implementation and record the command and result.
2. A database or Redis setup/dependency failure may be classified as `environment-blocked`; record the affected test, skipped coverage, and dependency limitation, then continue only if no blocking failure remains.
3. Compilation failures, assertion failures, and unknown failures block delivery by default. Report them to the user and ask for confirmation; with explicit user consent, delivery may continue with mandatory disclosure in the report and PR body.
4. Immediately before the commit, call `user_confirm` for the exact paths and commit message. After confirmation, stage only those paths and commit; never use a blanket add.

## 5. Final synchronization and PR

Before opening a PR:

1. Synchronize the feature branch with `git_repo(operation="sync_branch", repository="<owner/repo>", branch="feature/{JIRA}")`. This tool fetches `origin/main` and `origin/feature/{JIRA}`, merges them into the local branch, and reports conflicts explicitly. Resolve conflicts manually if reported, then re-run sync. Never rebase.
2. Run the final applicable tests with the same failure classification. `environment-blocked` must be disclosed; compilation, assertion, and unknown failures block the PR by default — report them to the user and ask for confirmation, and proceed only with explicit user consent plus mandatory disclosure.
3. Push with `git_repo(operation="push", repository="<owner/repo>", branch="feature/{JIRA}")`. Never use `--force`, `--force-with-lease`, or rebase on `main` or a shared branch. If push is rejected, run sync_branch again and retry.
4. Call `github(operation="create_pr", head_branch="feature/{JIRA}", base_branch="main")` only after a successful push.

If create_pr returns HTTP 422, the GitHub tool must query open PRs by exact `owner:head` and `base`. Return `already_exists` only for one match; return an explicit error for zero or multiple matches.

Do not approve or merge the PR. Report PR URL/number, exact changed paths, test results, any `environment-blocked` limitation, and blockers.
