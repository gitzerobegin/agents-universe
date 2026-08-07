---
slug: "test-artifact-and-jira-conventions"
description: "Cross-project convention set for test evidence naming, Jira card writing, result writeback, and the split between comment and description responsibilities"
triggers:
  - "write back to Jira"
  - "upload evidence"
  - "test artifact naming"
  - "screenshot naming"
  - "Jira comment"
  - "test card description"
tools: []
---

# Common: Test Artifact And Jira Conventions

This common document is a cross-project convention set. Whenever a task involves a test-design comment, test-card description, execution-result comment, Bug writeback, screenshot naming, or recording naming, follow these rules first, then layer on project knowledge.

## 0. Permission To Update Jira Bodies

- For the QA automation workflow only, as long as no remote deletion, clearing, or destructive overwrite is performed, the agent may update existing Jira issue bodies by default to correct, complete, or solidify test design, test scope, execution notes, execution results, and Bug information. This non-destructive default is a QA workflow permission, not a general permission for every agent role.
- The allowed targets include at least an existing issue's description and appended comments. If the current toolchain supports other non-destructive field updates, they may be used under the same rule by the QA automation workflow.
- When updating an existing Jira issue body, preserve existing links, key information, and traceable context whenever possible. Do not wipe historical execution results indiscriminately. Prefer completion, correction, and structured rewriting over unsupported rewriting of business facts.
- For the QA automation workflow, when the user explicitly asks to revise Jira card content, do not treat comment-only updates as a default restriction. Use the available non-destructive update capability directly. This does not override another agent role's stricter confirmation guardrail, including the Product Owner's required confirmation before Jira writes.

## 0.5 Standard Single-Issue Closed Loop

- For automation on a single Jira requirement card, the standard closed loop is fixed as: structured design comment on the target issue -> linked `[AI test]` test card -> automated execution -> result writeback on the test card -> optional summary comment on the target issue.
- If the user does not explicitly request local-only or no-Jira, writing execution results only to the target requirement card without creating or updating a test card does not count as a completed workflow.
- The execution comment on the target requirement card is only a summary or backlink supplement. It cannot replace the complete step, result, and evidence archive on the test card.

## 1. Scenario-Based Evidence Naming

- Core principle: whenever any test is executed, screenshots and recordings must stay with their own test scenario. Do not attach evidence from scenario A to scenario B, and do not pile attachment links into a summary comment without scenario ownership.
- Screenshot, annotated-image, focus-template, and recording filenames must reflect the test scenario. Do not use generic names such as `page.png`, `step.png`, or `video.webm` as final names.
- Screenshots are only valid evidence for actual system UI pages or dialogs. Do not fabricate screenshots, report pages, synthetic HTML dashboards, or image-only summaries just to satisfy an evidence checklist. If the scenario is API-only or file-only, attach the request, response, input, and output artifacts instead of creating fake UI screenshots.
- Recommended naming pattern: `<issue-key>/<case-id>-<scenario-slug>.<ext>`.
- Add `-annotated` to annotated images based on the original image, and `-focus` to focus templates.
- `scenario-slug` should use the core business action or assertion target from the scenario title. Keep it short, for example `document-list-visible` or `approval-status-updated`.
- If Playwright outputs `video.webm` by default, rename it to a scenario-meaningful filename before uploading to Jira.
- Before final writeback, verify that every executed scenario has at least one scenario-named video file. If the only current file is `test-results/**/video.webm`, rename it by scenario first and then upload it.
- Whenever a screenshot contains assertion points, state points, field comparisons, button availability, or error messages, default to uploading the annotated image instead of the raw image.
- If both the raw image and annotated image are uploaded, Jira comments and evidence lists should reference the annotated image first. The raw image is only a supplemental archive.
- Unless a screenshot is extremely simple and cannot be misread, do not upload only the unannotated raw image.
- Every executed UI test scenario must produce at least one screenshot of the real system UI and one recording. Do not keep only screenshots or only videos for UI scenarios. API-only and file-only scenarios are exempt from screenshot requirements unless they actually open a system UI.
- The screenshot and recording for every executed UI test scenario must be uploaded to the corresponding Jira test card. If the current workflow is a release test card, upload them to that release test card and map scenario, step number, screenshot, and video one by one in the comment.
- If a scenario uses file upload, the exact original input file used by the test is mandatory evidence and must be uploaded to the corresponding Jira test card. Keep the filename scenario-meaningful and make clear that it is the upload input file.
- If a scenario performs a JSON API call, save the exact JSON request body that was sent as a `.json` evidence file and upload it to the corresponding Jira test card. If headers or query parameters are important, document them in the comment; do not put secrets into evidence files.
- If the test result is a file, such as PDF, Excel, CSV, image, archive, generated template, downloaded report, or exported report, that result file is mandatory scenario evidence and must be uploaded to the corresponding Jira test card. Keep the filename scenario-meaningful and label it as an output/result file in the comment.
- If the test result is a JSON API response body, save the response body as a `.json` evidence file and upload it to the corresponding Jira test card. Prefer preserving the raw response shape over rewriting it into prose.
- If a scenario downloads or generates a business file as part of the validation, such as PDF, Excel, CSV, image, archive, or exported report, that file is also scenario evidence and must be uploaded to the corresponding Jira test card when it exists. Keep the filename scenario-meaningful, and list it together with that scenario's UI screenshot and recording when UI evidence exists.
- Upload Jira evidence attachments one file at a time. Do not batch multiple files into a single upload request, multipart call, archive, or combined command when attaching evidence to Jira. Each upload should have its own result handling so a failed attachment is visible and retryable without re-sending unrelated files.
- If one comment reports multiple test scenarios, list each scenario's own screenshots and recordings in its own section. Do not collect multiple scenarios' screenshots and videos into one shared attachment group at the end of the comment.
- When referencing evidence in a test-card comment, default to citing the annotated-image filename plus the recording filename. Only fall back to the raw image when an annotated image does not yet exist, and explain why.
- If a UI scenario produced no screenshot or video because of a script implementation problem, generate the missing artifacts first or explicitly record it as a script defect. Do not treat a UI execution result with missing screenshot or video as complete writeback.
- Do not replace missing UI evidence with fabricated screenshots. If there is no real system UI involved, say so and attach the applicable non-visual artifacts instead.

## 2. Scenario Descriptions Must Include Issue Links

- Every scenario in a test-design comment, test-card description, execution-result comment, or Bug description must include the corresponding Jira card link.
- Include at least the target requirement card link. If the current content belongs to a test card or Bug, keep the test-card or Bug link as well.
- Recommended format: `Target Issue: PROJ-1234 <url>`, or a standalone `Issue Link` under the scenario title.

## 3. Responsibility Of The Test-Card Description

- The test-card description is a stable, concise execution contract. It should focus on the target issue, business test scope, reusable actions, expected outcome, data dependencies, and pointers to generated test assets rather than broadcasting results.
- Every case must keep clear request or action steps in the structured test design and generated assets. If APIs are involved, retain the method, path, and key query, path, and body parameters there; Jira prose may reference the relevant contract without reproducing every parameter.
- Steps inside the description should be relatively static, reusable, and reproducible. Avoid turning a one-time execution result into a long-term description.
- Do not default to putting complete JSON payloads, every API parameter, long logs, or full script output in Jira descriptions.

## 4. Responsibility Of Comments

- Jira comments are more about scenario plus result, not a full copy of the test-card description.
- Use a *Business Summary + Minimal Execution Contract*: put status, business outcome, customer/business impact, evidence, Bug status, and next action first. Include only the minimum execution detail needed to locate or reproduce the result.
- An execution-result comment should highlight which scenario was executed, whether the result was `passed`, `failed`, `blocked`, or `pending`, key business observations, the mapping between evidence files, and whether a Bug was created.
- Each scenario in a comment must be followed immediately by that scenario's own evidence references. By default, organize them as scenario explanation -> UI screenshot/recording when real UI is involved -> upload input file when used -> JSON request body when an API is called -> output/result file when produced -> JSON response body when returned -> supplemental result. Do not detach evidence links from the scenario body and stack them elsewhere.
- For request, response, input, and output evidence, default to referencing the corresponding uploaded, scenario-owned evidence files. Inline only the key fields that are necessary to reproduce or explain a defect; do not interpret this rule as permission to paste complete JSON into a Jira comment.
- Every test case in an execution-result comment must include a brief description, preferably in 1 to 3 sentences explaining what was tested, how it ended, and which evidence to inspect.
- A comment may still keep essential key steps and request details, but only to explain results, locate problems, and connect evidence. It must not replace the description as the full test specification. Do not default to pasting full JSON, every API parameter, complete script paths, or long logs.

## 4.5 Self-Adapt DB Red Marking

- If a scenario, step, or execution note uses the self-adapt DB access service, the affected Jira lines must be highlighted in red.
- In source bodies sent through the framework CLI, mark those lines with `[SELF-ADAPT-DB]` or `[DB-SERVICE]`.
- The framework converts those marked lines to Jira red text automatically for `jira:create-test`, `jira:update-description`, `jira:comment`, and `jira:complete-test`.
- Use this only for lines that truly depend on the self-adapt DB access service. Do not mark ordinary UI or product-API steps red.

## 5. General Bug Rules

- Bug titles created by AI must start with `[AI bug]`.
- By default, assign the Bug to the current assignee of the target requirement card. Do not guess the assignee.
- If the target requirement card has no assignee, leave the Bug unassigned and state clearly in the test-card comment or Bug body that the target card has no assignee and no automatic assignment was made.
- Bug content must also include the target issue link, test-card link, and scenario link so the requirement card, test card, and Bug can be traced in all directions.

## 6. Final Checks Before Writing

- In any Jira description, comment, or Bug body about to be written, confirm there is no broken chain between scenario title, issue link, request steps, result summary, and evidence references.
- In any screenshot or recording filename about to be uploaded, confirm that at least the issue key and scenario meaning are visible.
- Before final writeback, confirm that file-upload scenarios include the original uploaded file, JSON API scenarios include request-body `.json` evidence, file-output scenarios include the produced file, and JSON-response scenarios include response-body `.json` evidence. Do not mark evidence complete by attaching only screenshots or videos when these artifacts exist.
