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
3. For an existing checkout, run the clean gate before any checkout, pull, or file operation. Stop for staged, unstaged, untracked, or unexpected changes and never overwrite user work.

## 2. Clean baseline and feature branch

For each repository, in this order:

1. Run `git_repo(operation="status")` as the clean gate.
2. Check out `main`.
3. Pull exactly with `git pull --ff-only origin main`. A non-fast-forward result blocks the repository.
4. Create or reuse exactly `feature/{JIRA}` from the updated `main`.

Never use a user-name branch. Never force-update `main`.

## 3. Plan confirmation and implementation

1. Read the direct control path and existing test patterns.
2. Call `user_confirm` before writing code with repositories, exact paths, approach, and acceptance-criteria coverage.
3. Implement only the confirmed scope on `feature/{JIRA}`. Do not modify generated files, secrets, lockfiles, or unrelated user changes.

## 4. First test and exact-path commit

1. Run the first applicable test immediately after implementation and record the command and result.
2. A database or Redis setup/dependency failure may be classified as `environment-blocked`; record the affected test, skipped coverage, and dependency limitation, then continue only if no blocking failure remains.
3. Compilation failures, assertion failures, and unknown failures block delivery.
4. Immediately adjacent to the commit, call `user_confirm` for the exact paths and commit message. After confirmation, stage only those paths and commit; never use a blanket add.

## 5. Final synchronization and PR

Before opening a PR:

1. Fetch the latest `origin/main` and remote `feature/{JIRA}`.
2. Merge the latest main and remote feature normally into the local feature branch. Resolve conflicts explicitly. Never rebase.
3. Run the final applicable tests with the same failure classification. `environment-blocked` must be disclosed; compilation, assertion, and unknown failures block the PR.
4. Push with an ordinary non-force push. Never use `--force`, `--force-with-lease`, or rebase on `main` or a shared branch. If push is rejected, stop and report divergence.
5. Call `github(operation="create_pr", head_branch="feature/{JIRA}", base_branch="main")` only after a successful push.

If create_pr returns HTTP 422, the GitHub tool must query open PRs by exact `owner:head` and `base`. Return `already_exists` only for one match; return an explicit error for zero or multiple matches.

Do not approve or merge the PR. Report PR URL/number, exact changed paths, test results, any `environment-blocked` limitation, and blockers.
