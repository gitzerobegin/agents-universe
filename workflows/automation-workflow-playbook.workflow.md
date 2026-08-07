---
slug: "automation-workflow-playbook"
description: "Default workflow reference for the quality-assurance agent — phase order, closed-loop rules, release regression flow, and Windows/PowerShell conventions"
triggers:
  - "Jira test design"
  - "automation generation"
  - "release regression"
  - "execution validation"
  - "result writeback"
tools: []
---

# Common: Automation Workflow Playbook

This common document is the default workflow reference for the `quality-assurance` agent. Whenever a task involves Jira test design, automation generation, execution validation, result writeback, or release regression, follow the phase order and closed-loop rules here first, then layer on project knowledge and the detailed instructions from the phase-specific skills.

This playbook defines workflow order, phase trimming, closed-loop requirements, and release rules. `workflows/test-artifact-and-jira-conventions.workflow.md` defines Jira writing, card linking, evidence naming, and the split between comment and description responsibilities. Both apply together.

Language governance: files under `workflows/` are repository-wide framework documents and must remain in English regardless of `AGENT_DEFAULT_LANGUAGE`. Project-scoped assets such as `projects/{project}/knowledge/**` and project Jira prose should follow `AGENT_DEFAULT_LANGUAGE` unless the user explicitly requests another language.

## 1. General Principles

- This is the agent's default workflow reference, not a runtime pipeline enforced by the repository.
- By default, execute the full Jira closed loop. Only trim phases when the user explicitly says local-only, no-Jira, or requests only one segment.
- Infer the active project first, then read `projects/{project}/knowledge/`. Only ask the user if the project cannot be inferred.
- When designing test cases for a Jira card, Git change analysis is mandatory. Do not design only from the Jira description.
- Verification-source priority is fixed as UI -> system-owned API -> self-adapt DB access service. Use the DB access service only as the last fallback.
- For UI scenarios, the navigation priority is real UI entry -> real clicks -> route/assertion checks. Do not shortcut to a deep link or `page.goto(...)` when the feature is reachable from the live UI, except for explicit direct-route negative checks after menu visibility has been validated or when no UI entry exists.
- PR review, approve, and merge are not part of the `quality-assurance` agent. Route those requests to `tech-lead`.
- In Windows / PowerShell scenarios, prefer UTF-8 file-backed payloads for long Jira bodies instead of relying on very long command-line arguments.

### Windows / PowerShell Chinese Text Handling

- When a probe, helper script, or one-off command needs Chinese UI text, keep the source in a UTF-8 file instead of passing raw Chinese through `tsx -e`, `tsx --eval`, or other inline command arguments.
- If inline execution is unavoidable, switch the current PowerShell session to UTF-8 first, then run the command. At minimum, set `chcp 65001`, `[Console]::InputEncoding`, `[Console]::OutputEncoding`, and `$OutputEncoding` to UTF-8 in the same session.
- Treat `????` in terminal-pasted selectors or assertions as a local shell/code-page problem first, not as proof that the product UI, Jira body, or repository file is corrupted.
- For durable automation code, prefer stable Unicode escapes for Chinese selectors and fixed UI anchors that are likely to be copied through Windows terminals; this avoids code-page corruption during ad hoc edits, terminal echo, and inline execution.
- Prefer file-backed payloads and file-backed temporary scripts for any content that mixes long text and Chinese characters, including Jira comments, Playwright probes, and API debug snippets.

## 2. Standard Single-Issue Closed Loop

1. Read project knowledge and confirm the active project.
2. If knowledge is insufficient, fill the gaps with Git, optional Confluence, the target application, and Kong / OpenAPI context.
3. Read the target Jira card, related issues, and acceptance criteria.
4. Design structured test cases: prefer UI or UI+integration, and retain related APIs, key parameters, scripts, assertions, and evidence requirements in the structured design and generated assets.
5. Write a business-readable test design summary plus the minimum execution contract back to a target Jira comment, then immediately read the comment back to confirm the content is complete and the structure is usable. Do not default to pasting full JSON, every API parameter, long logs, or complete script output into Jira.
6. Create or update a linked `[AI test]` test card based on the confirmed design comment.
7. Generate the Playwright script from the confirmed design comment or test-card scope.
8. Execute the script and collect scenario-level screenshots and recordings. For UI scenarios, drive the page through the same visible entry points a user would use before asserting the target page or action result. Whenever a screenshot carries multiple assertion points, state points, field comparisons, or error messages, default to generating and writing back an annotated screenshot first. Then validate evidence completeness, classify failures, create or update a Bug only for product defects, and complete Jira writeback.
9. Write new knowledge back to `projects/{project}/knowledge/`, and clean up temporary files created for the run.

## 3. Release Regression Flow

1. Read release metadata and the scoped issue list from a release URL or version id.
2. Infer the active project from release metadata first instead of asking the user immediately.
3. Combine the release scope, project knowledge, and Git context into a complete release regression plan.
4. Card-level regression coverage and main-flow regression must be presented separately, not merged into a single list.
5. Each release issue must either map to at least one regression scenario or enter the untestable list with a specific reason.
6. If Jira asset creation is enabled, create one release summary test card and one corresponding test cycle.
7. Bugs raised by card-regression failures must link to both the release test card and the original issue. Bugs raised by main-flow failures must link only to the release test card.
8. Execution writeback must distinguish `passed`, `failed`, `blocked`, and `partially validated`, and include direct attachment links when available.

## 4. Workflow Slices

### Test Design

- Coverage: requirement reading, project context, Git calibration, structured test design.
- Main outputs: structured test cases with complete internal execution fields, plus a business-readable test-scope summary and minimal Jira execution contract.

### Automation Development

- Coverage: generate the Playwright script from confirmed design and persist Jira test assets.
- Main outputs: generated script and internal execution artifacts, with concise test-card scope and pre-execution notes.

### Regression Validation

- Coverage: execution, annotated evidence, evidence validation, failure classification, Bug handling, Jira writeback, temporary file cleanup.
- Main outputs: execution result, evidence set, failure classification or Bug key, test-card/requirement-card writeback result.

### Release Regression

- Coverage: release scope reading, card-level regression and main-flow design, release-level Jira assets, release-specific Bug linking rules.
- Main outputs: release summary test card, test cycle, card-regression list, untestable-card list, main-flow regression list, SIT-style writeback result.

## 5. Relationship With CLI Templates

- `jira:create-workflow-subtasks` still keeps the minimal machine-readable template registry for creating `test-design`, `automation-development`, `regression-validation`, and `release-regression` subtasks.
- This common document is the human-readable source of truth for the workflow. Runtime code should not keep duplicating large workflow explanations.

## 6. Key Closed-Loop Requirements

- Unless the user explicitly trims the scope, single-issue automation must complete the closed loop `design comment -> test card -> execution -> result writeback -> optional target-issue summary`.
- Evidence must match the test type for each executed scenario. UI scenarios must have at least one real product/system UI screenshot and one recording, both renamed per scenario before Jira writeback; unless a screenshot is extremely simple and has no risk of ambiguity, default to an annotated screenshot rather than the raw image. API-only and file-only scenarios must preserve the corresponding request/response or input/output evidence instead and must not fabricate screenshots. Keep applying the existing evidence ownership, naming, attachment, and read-back rules.
- Failures must be classified first before deciding whether to create a Bug. Do not automatically treat a script defect, environment timeout, or test-data issue as a product defect.
- Result writeback must land on the test card. A comment on the target requirement card can only be a summary or backlink and cannot replace the complete record on the test card.
