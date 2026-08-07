---
slug: "integration/pr-review-manager"
description: "Review PR checks, code defects, and Jira requirement satisfaction, and output findings plus a risk conclusion"
---

# Skill: PR Review Manager

## Trigger Conditions

- The user asks to `review` a PR.
- The user asks to `review 仓库里的 PR`, meaning to review the PRs in the repository.
- The user asks to see all open PRs in the current repository.
- The user asks to see which PRs currently need their review.
- The user asks to see the current user's open / opening PRs, meaning open PRs created by other users that request review from the current authenticated user across repositories.
- The user asks to confirm whether `all checks have passed`.
- The user asks to determine whether the implementation has bugs / regressions / risks.
- The user asks to verify whether the implementation satisfies the Jira requirement referenced in the commits.
- A tech lead needs a quality gate before approve or merge.

## Goal

Produce an actionable review conclusion for a PR, covering at least these three parts:

1. Whether CI / checks passed.
2. Whether the current changes contain bugs, regression risks, or obvious implementation defects.
3. Whether the Jira requirements linked from the changes are satisfied correctly, or whether there are omissions, deviations, or out-of-scope implementation.

## Default Principles

1. Prefer using the GitHub Enterprise API and the local codebase to perform the review; do not rely on the web page.
2. Findings come first: report bugs / risks / unmet requirements before giving the summary.
3. If no issue is found, explicitly write `No findings` and also state the remaining risks or testing gaps.
4. All external calls must have a timeout.
5. Do not leak tokens, passwords, or sensitive request headers.

## Prerequisite Reading

Before starting the review, read the following capabilities and context first:

1. `agents/skills/integration/git-pr-manager.md`
2. `agents/skills/integration/git-repo-reader.md`, when historical Jira-linked change scope is needed beyond the live PR diff
3. `agents/skills/integration/jira-analyzer.md`
4. If the task belongs to a specific project, then read the relevant knowledge under `knowledge/`

## Input Parsing

PR review can accept any of the following anchors:

- PR URL
- owner/repo + PR number
- PR number in the current repository
- branch name
- commit SHA

If the user does not provide a specific PR anchor and instead says `review 仓库里的 PR` or `看哪些 PR 需要我 review`, enter `review-queue` mode:

1. If the user asks for all open PRs in the current repository, or says `review 仓库里的 PR`, first fetch all open PRs from the current remote repository.
2. If the user explicitly asks for PRs that need their review, first resolve the current login with GitHub Enterprise `GET /user`.
3. If the user asks for the current user's open / opening PRs or PRs that need their review, first resolve the current login with `github(operation="get_user")`, then prefer `github(operation="list_prs", reviewer="<login>", state="open", all_repos=true)` using the resolved login.
4. Only use the author queue when the user explicitly says PRs created/authored by the current user; then prefer `github(operation="list_prs", author="<login>", state="open", all_repos=true)`.
5. If the reviewer wrapper is unavailable, fall back to GitHub search with `is:open is:pr review-requested:<login> archived:false` (substituting the resolved login). If the explicit author wrapper is unavailable, fall back to GitHub search with `is:open is:pr author:<login> archived:false`.
6. Run this skill on each PR in the queue one by one rather than only returning the PR list.
7. If no PR matches, explicitly return `No findings; no open PRs in the current remote repository.`, `No findings; no pending review PRs for the current reviewer.`, or `No findings; no open PRs authored by the current user.` according to the requested queue.

If the user does not explicitly provide a Jira key, it must be reverse-located from the following sources:

1. PR title
2. branch name
3. PR body
4. commit messages

Recommended Jira key regex:

```text
[A-Z][A-Z0-9]+-\d+
```

If multiple Jira keys are extracted, determine the primary key using the main title, branch name, and commit frequency. If it still cannot be determined, you must tell the user that the reference is ambiguous.

## Execution Steps

### Step 0: Discover the Review Queue (repo-level review only)

When the input is not a single PR but a repo-level review:

1. If the target is all open PRs in the current repository, directly read the open PRs from the current remote repository:

```text
GET /repos/{owner}/{repo}/pulls?state=open&per_page=100
```

2. If the target is PRs in the current repository that need the current user to review, get the current GitHub Enterprise login first:

```text
GET /user
```

3. Then prefer `github(operation="list_prs", reviewer="<login>", state="open", all_repos=true)` so the queue result is already executable for later detail, approval, and merge commands.
3.5. If that wrapper is unavailable, fall back to GitHub search with `is:open is:pr review-requested:<login> archived:false` (substituting the resolved login).
3.6. If search is also unavailable, fall back to reading open PRs in the current repository and filtering by `requested_reviewers` against the current login.
3.7. If the target is the current user's open / opening PRs across repositories, treat it as the review-requested queue: resolve the current login via `github(operation="get_user")` first, then prefer `github(operation="list_prs", reviewer="<login>", state="open", all_repos=true)`. Only use `--author <login>` when the user explicitly asks for PRs authored/created by the current user.
4. Run the subsequent review steps only on the matched PRs.

### Step 1: Inventory the PR Basics

Fetch at least:

- repo
- PR number
- title
- author
- base / head
- state / draft
- head SHA
- changed files
- commits

Recommended endpoints:

```text
GET /repos/{owner}/{repo}/pulls/{number}
GET /repos/{owner}/{repo}/pulls/{number}/files?per_page=100
GET /repos/{owner}/{repo}/pulls/{number}/commits?per_page=100
```

### Step 2: Check Whether `all checks have passed`

For the PR head SHA, inspect both categories of status:

1. combined status
2. check runs

Recommended endpoints:

```text
GET /repos/{owner}/{repo}/commits/{sha}/status
GET /repos/{owner}/{repo}/commits/{sha}/check-runs?per_page=100
```

Decision rules:

- If the combined status is not `success`, treat that as not fully passed by default.
- If any check run has `status != completed`, treat it as still running or pending, and do not conclude that everything passed.
- If any check run has conclusion `failure`, `timed_out`, `cancelled`, `action_required`, or `startup_failure`, treat that as not fully passed.
- `success`, `neutral`, and `skipped` can be treated as non-blocking.
- If the repository's required checks cannot be read directly, do not fabricate a `required passed` conclusion. Only report whether the observed checks all passed or whether failures / pending checks remain.

The output must list at least:

- overall conclusion: passed / not passed / inconclusive
- failing or pending check names
- if all checks are green, also state which head SHA was checked

### Step 3: Perform the Code Implementation Review

Prefer static review using the local repository and the PR diff. Focus on:

1. Whether the control flow truly covers the main requirement path.
2. Whether the new logic misses exceptions, null handling, boundary conditions, or permission checks.
3. Whether fields are inconsistent across the changed API / DTO / UI.
4. Whether old callers, tests, configuration, exports, and scheduled jobs on the call chain were updated together.
5. Whether the implementation changes only the happy path and leaves negative paths uncovered.
6. Whether timeout, retry, polling, and asynchronous waiting behavior follow repository rules.
7. Whether there are obvious errors in logging, error handling, return values, or branch conditions.
8. Whether necessary tests are missing, or existing tests cannot cover the new behavior.

If a problem cannot be determined from the diff alone, prefer one hop to the code that directly controls that behavior rather than doing a broad search.

### Step 4: Fetch the Jira Requirement and Align the Implementation

After a Jira key is identified from the PR / commits:

1. Read the Jira issue details.
2. Extract the summary, description, acceptance criteria, labels, and key business rules.
3. Read Jira comments when necessary to confirm whether there is additional scope or clarification.
4. Map the Jira requirements one by one to the files, interfaces, pages, and behaviors changed in the PR.

Focus on these deviations:

- A key scenario required by Jira was not implemented.
- The implementation used the wrong status transition, field mapping, or permission model.
- Jira required UI behavior, but the PR only added API work or only changed text.
- Jira required boundary / exception handling, but the PR only handled the main path.
- The Jira key referenced in commits is obviously inconsistent with the actual module being changed.
- The PR includes extra changes that have no corresponding Jira requirement or explanation.

### Step 5: Output the Review Conclusion

Default output order:

1. Findings
2. Open questions / assumptions
3. Check summary
4. Jira alignment summary
5. Brief review report

Each finding must include at least:

- severity
- file / symbol / API / behavior anchor
- why it is a problem
- what user-visible or integration-visible impact it may cause

If the user explicitly asks for approve / merge decision support, add one clear recommendation:

- `approve-safe`
- `approve-with-risks`
- `do-not-approve`

The relationship between `recommendation` and the approval gate is:

- `approve-safe`: treat the review as passed; approval is allowed to proceed by default.
- `approve-with-risks`: treat the review as not passing the default approval gate; skip approval by default and return the risks to the user as feedback.
- `do-not-approve`: explicitly disallow default approval; approval must be skipped and blocking findings must be returned.

### Brief Review Report

At the end of every completed code review, include a concise report with these items. Keep each item short; when uncertain, list only a few high-signal uncertainty points or deviation points rather than a long inventory.

1. `Context completeness (confidence)`: state whether the review context was complete enough to judge the PR, and give a confidence level such as high / medium / low. Base it on whether the PR diff, related local code paths, checks, Jira issue, Jira comments, and project knowledge were available.
2. `Jira certainty`: state whether the Jira card was clearly identified and whether the card content was sufficient. If uncertain, list the small number of uncertain points, such as ambiguous Jira key, missing acceptance criteria, unclear comments, or unavailable Jira details.
3. `Final code vs card consistency`: state whether the final code appears consistent with the Jira card. If not fully consistent, list a few possible deviations, such as missing scenario, mismatched field/state/permission behavior, API-only implementation for a UI requirement, or unexplained scope creep.
4. `Project convention consistency`: state whether the PR follows repository and project conventions. If not fully consistent, list a few possible convention deviations, such as missing tests, wrong module boundary, missing timeout handling, inconsistent connector/orchestration layering, or non-standard naming / file placement.
5. `Other potential issues`: list a few additional risks that do not fit the above categories, such as residual regression risk, incomplete observability, migration/configuration risk, unclear rollout behavior, or unverified edge cases.

## Suggested Findings Severity

- `high`: causes incorrect results, data errors, permission errors, main-flow failure, or a key unmet requirement
- `medium`: clear regression risk, missing boundary handling, incomplete exception handling, or a significant testing gap
- `low`: readability issues, minor consistency issues, low-probability risk, or a non-blocking defect

## Recommended Output Structure

```json
{
  "checks": {
    "headSha": "abc123",
    "overall": "not passed",
    "failing": ["build", "unit-tests"],
    "pending": []
  },
  "jira": {
    "key": "PROJ-1234",
    "summary": "...",
    "alignment": "partial"
  },
  "briefReport": {
    "contextCompleteness": { "confidence": "medium", "note": "PR diff and Jira were available; related downstream service was not inspected." },
    "jiraCertainty": { "status": "clear", "uncertainPoints": [] },
    "codeVsCardConsistency": { "status": "partial", "possibleDeviations": ["Missing negative permission case"] },
    "projectConventionConsistency": { "status": "mostly consistent", "possibleDeviations": ["No focused regression test added"] },
    "otherPotentialIssues": ["Manual rollout behavior not verified"]
  },
  "findings": [
    {
      "severity": "high",
      "title": "Missing permission guard on reviewer action",
      "anchor": "src/pages/detail/index.vue",
      "impact": "non-authorized users can see the action"
    }
  ],
  "recommendation": "do-not-approve"
}
```

If this is a review queue, it is recommended to wrap the results as:

```json
{
  "repo": "your-org/your-repo",
  "openPrs": 2,
  "results": [
    {
      "pr": 123,
      "checks": { "overall": "passed" },
      "findings": [],
      "recommendation": "approve-safe"
    }
  ]
}
```

## Verified Experience

- `checks` all green only means automated validation passed; it does not mean the implementation satisfies Jira.
- After extracting the Jira key from the commit / branch / PR title and then aligning the requirement, it is easier to discover that the implementation is off-target or only half-finished than by looking only at the PR diff.
- For review tasks, the check status and requirement satisfaction must be reported separately; one cannot substitute for the other.
- For repo-level review, the default target is all open PRs in the current repository. Only when the user explicitly says they want PRs that need their review should the flow switch to reviewer-filter mode, and that mode should prefer the local wrapper `fetch:git-prs --reviewer <login> --state open --all-repos true` before falling back to raw search.
