---
slug: "testing/jira-test-case-manager"
description: "Read test design from a Jira comment, create a test card, and link it to the target requirement card"
---

# Skill: Jira Test Case Manager

Ensure `workflows/test-artifact-and-jira-conventions.workflow.md` is loaded. If it is not yet loaded for the current task, read it first and follow its shared Jira writing, card-linking, and evidence rules.
Ensure `workflows/automation-workflow-playbook.workflow.md` is loaded. The single-issue automation phase order, trimming rules, and default writeback requirements come from that common document; this skill only adds execution details for the test-card management phase.

- Only skip test-card creation or result writeback when the user explicitly asks for local-only or no-Jira.
- If the user did not explicitly narrow the scope, do not stop after writing results only to the target requirement card.

## Triggers

- The workflow enters the test-card flow stage.
- The user asks to materialize the test design into a Jira test card.
- A structured and readable test-design comment already exists and must be converted into executable test assets.

## Goal

Convert the test design in the target issue comment into a Jira test card, automation-script input, and target-issue linkage, then write execution results back to the test card after the run.

## Execution Steps

1. If the target issue does not yet have a structured test-design comment, write that comment to the target issue first. Only enter the test-card flow after the comment has been written and verified by readback.
2. Read the target issue comments and prefer the latest test-design comment that is both recent and structurally complete.
3. Immediately read the target issue comments back after the comment is written. Confirm the latest comment's body, comment id, and structure, then treat that comment as the sole input source for the downstream test-card flow.
4. Generate the test-card title. The default recommended format is `[AI test][UI][<TARGET-KEY>] <summary>`. For pure API scenarios, use `[AI test][API][<TARGET-KEY>] <summary>` and pass `test_kind="api"` to `jira(operation="create_test_issue", ...)`.
5. Create the Jira test card:
  - Issue type: the system injects `JIRA_TEST_ISSUE_TYPE` from integration settings / environment variables; when unset the tool defaults to `Test`. Do not read it from knowledge files or invent a value.
  - The description must contain a stable, concise execution contract: target issue and link, business test scope, reusable actions and expected outcome, data dependencies, and pointers to the generated test assets. Keep the detailed UI/API/DB parameters, scripts, assertions, and evidence in the structured test design and generated artifacts; include a specific technical detail in Jira only when needed to reproduce or explain a defect.
  - Steps in the description should be written as requests or actions. Do not put the main execution-result body into the description.
  - If any step uses the self-adapt DB access service, prefix that source line with `[SELF-ADAPT-DB]` so the framework renders it in red in Jira.
6. Link the test card to the target issue. The system injects `JIRA_TEST_LINK_TYPE` from integration settings / environment variables; when unset the tool defaults to `Tests`. Do not read it from knowledge files.
7. When needed, write minimal technical anchors or artifact pointers back into the test-card description or comment. Keep the complete execution result in the structured test design, execution artifact, or generated assets; do not default to copying it into Jira prose.
8. If the run produces real system UI screenshots or other key visual evidence from an actual product page/dialog, upload those screenshots to the corresponding test card and explain in the comment which case or scenario each screenshot belongs to. Always use `jira(operation="add_attachment", ...)` for uploads, and upload files one by one rather than batching multiple attachments into a single Jira request.
8.1 Every executed UI case must include at least one real-system-UI screenshot and one recording attachment. API-only and file-only cases must not fabricate screenshots just to satisfy a visual evidence checklist.
8.2 If the case uploads a file, upload the exact original input file used by the test to the Jira test card as evidence.
8.3 If the case calls a JSON API, save the exact JSON request body as a `.json` file and upload it as evidence. Do not include secrets in the saved request evidence.
8.4 If the test result is a file, upload that output/result file as evidence. If the test result is a JSON response body, save it as a `.json` file and upload it as evidence.
9. If one screenshot contains multiple assertion points, state points, or error points, first use the `screenshot-annotator` skill to generate a focus template and an annotated screenshot, then upload that annotated screenshot to Jira so reviewers can read it unambiguously.
10. After a successful test run, write the execution summary to a test-card comment and transition the test card to the done state with `jira(operation="transition_issue", issue_key="...", transition_name="Task Done")`. The recommended transition name is `Task Done` — first call `jira(operation="get_transitions", ...)` if the exact name for your Jira instance is uncertain.
11. After a failed test run, in addition to writing the failure result back to the test card, create or update the corresponding Bug. Bug titles must start with `[AI bug]`, and by default the Bug is assigned to the assignee of the target requirement card. The Bug must contain at least the failed scenario, detailed reproduction steps, related APIs and parameters, expected result, actual result, evidence links, and links back to the target requirement card and the test card.
12. If you need to add an execution-summary comment to the target requirement card, that comment may only serve as a summary or backlink to the test-card result. It cannot replace the complete execution record and evidence on the test card.

## Jira Writing Format

- Test-card titles, test-card description headings, and test-card result/update comments must use the same leading marker as the test-card summary: `[AI test][UI][<TARGET-KEY>]` for UI or UI+integration cases, and `[AI test][API][<TARGET-KEY>]` for pure API cases. Do not invent adjacent markers such as `[AI test update result]` when updating an existing test card.
- For Jira descriptions and comments, prefer Jira wiki syntax over GitHub Markdown when writing through Jira fields: use `h2.` / `h3.` headings, `*` bullets, `#` numbered steps, and `||header||` tables. Avoid `##`, long Markdown tables, and long backtick-heavy paragraphs because they often render poorly in Jira.
- Put the result or current status in the first visible paragraph. A reader should not need to scan the whole comment to learn whether the item is `passed`, `failed`, `blocked`, or `pending`.
- Use a *Business Summary + Minimal Execution Contract*: state the business scenario, status, outcome, customer/business impact, evidence, Bug, and next action; include only the minimum execution detail needed to locate or reproduce the result. Do not default to pasting full JSON, every API parameter, complete script paths, or long logs into Jira comments.
- Separate historical execution results from the current result. If an old run used historical sample data and a later update changes the test to fresh data, mark the old result as historical evidence only and state that it does not represent the updated scenario.
- Prefer short status tables for summary comments. Include at least: test-card scenario status, current execution result, historical execution result if relevant, linked Bug if relevant, and next action.
- Keep test-card descriptions stable and concise: scope, data-preparation rule, case table, reusable steps, APIs, and evidence requirements. Do not paste long narrative execution summaries into the description.
- If a comment was written with a wrong marker or unclear result, do not delete or overwrite remote comments. Add a corrected follow-up comment with the standard `[AI test][UI|API][<TARGET-KEY>]` marker and state which earlier comment it supersedes.
- Always read back the Jira issue or comment after writing and verify the marker, first-paragraph result, table rendering, and Chinese text readability before continuing.

## Output Constraints

- Do not bypass the comment and reconstruct test scope directly from the Jira description.
- If the comment does not yet contain structured and readable test design, add the comment first and then create the test card.
- In Windows / PowerShell environments, do not pass multi-line Markdown or long Chinese-rich bodies directly as long CLI arguments. Use the `jira` tool with the `description` or `comment_body` parameter directly.
- For long bodies such as Jira comments and test-card descriptions, always read them back immediately after submission. If the result is garbled, truncated, or only the first line was written, stop the downstream flow and fix the body first.
- For the same target issue, the test card must explicitly reference the target issue key and the source comment so the linkage is not lost later.
- Scenario descriptions in the test-design comment, test-card description, execution-result comment, and Bug must all include the target-issue link.
- In the structured test design and generated test assets, every case must retain executable steps. If API calls are involved, retain the request method, endpoint path, and key query, path, and body parameters there. Jira-facing descriptions and comments may reference the relevant contract without reproducing every parameter; do not write only an unexplained API name.
- If a self-adapt DB access service call is used, explain why UI and the system's own API were not enough, and mark the affected lines with `[SELF-ADAPT-DB]` or `[DB-SERVICE]`.
- The test-card description focuses on request, steps, and scope. The comment focuses on scenario, result, and evidence. Do not make them identical.
- When the user asks to revise the body of an existing Jira card, you may update the description of the test card or other Jira cards directly to solidify the latest test scope, execution notes, or corrected structured content. Do not default to comment-only append behavior.
- Results must be written back to the test card after a successful run. Failures must also be written back, but do not automatically complete the test card.
- If an executed case is missing a scenario-named recording attachment, do not continue with the final writeback. Generate the missing video artifact first or record the problem as a script or process defect.
- If a test failure exposes a product defect instead of a script, environment, or intermittent data problem, you must create or update a Bug and include the Bug key in the test-card comment.
- If real system UI screenshot evidence exists, it must be uploaded to the corresponding Jira test card. Do not only mention a local file path in the comment.
- If an executed UI case is missing a screenshot or recording, generate the missing scenario-named attachments first and then write the final comment. Do not write only "recorded" or "captured" when Jira has no corresponding attachment.
- Do not create synthetic screenshots from HTML summaries, JSON dumps, local reports, or fabricated pages. Screenshots should capture only the product/system UI surface under test.
- File-upload input files, JSON request-body files, file outputs, and JSON response-body files are first-class Jira evidence and must be attached when the scenario uses or produces them. Do not treat screenshot/video evidence as a substitute for these artifacts.
- The screenshots and recordings for each case must belong only to that case or scenario. Do not mix videos and screenshots from multiple cases into the same trailing comment block, and do not use evidence from one case to support another.
- If a screenshot contains multiple key information points, upload the annotated version first. The raw image may be kept as a supplemental attachment, but the raw image alone is not enough when the focus needs explanation.
- Screenshot, annotated-image, and recording filenames must reflect the test scenario. Do not use default names such as `video.webm` as the final Jira attachment name.
- The recommended test-card description sections are:
  - `[AI test][UI|API][<TARGET-KEY>]` conclusion / current status
  - Target Issue
  - Source Comment
  - Test Scope
  - Test Steps
  - APIs / Objects
  - Minimal Technical Anchors (only when needed to locate or reproduce a defect)
  - Artifact Pointers (only the necessary links or paths to structured test design and generated assets)

  Complete fields such as API parameters, script contents or paths, execution notes, assertions, logs, and full results remain in the structured test design, execution artifacts, or generated assets. Jira should retain only the pointers needed for traceability, reproduction, and evidence review.

Current implementation notes:

- Use the `jira` tool for all Jira operations. Authentication is handled automatically.
- Use `jira(operation="add_attachment", issue_key="<TEST-KEY>", file_path="<relative-path>")` for attachment upload. Invoke it separately for each file.
- Use `jira(operation="update_assignee", issue_key="<KEY>", assignee_account_id="<ID>")` or `assignee_name="<name>"` only when assignment is part of the current workflow.
- Use `jira(operation="transition_issue", issue_key="<KEY>", transition_name="<name>")` only after confirming the intended transition through `get_transitions`.
- For evidence upload: upload attachments first, then add a comment summarizing the execution with references to the uploaded files.
- After a screenshot upload succeeds, the comment should still explain which case or scenario that screenshot belongs to.
- When writing execution results back, do not record only pass or fail. Preserve the business result, impact, evidence, Bug status, and next action, plus the minimum key step or assertion needed for traceability. Keep the complete actual API calls, parameters, assertions, script output, and logs in the execution artifact or evidence, not by default in Jira prose.
- After creating a failure Bug, immediately read it back and verify the body is complete and linked correctly.

## Recommended Tool Calls

```json
jira(operation="get_comments", issue_key="<JIRA-KEY>")
jira(operation="get_transitions", issue_key="<TEST-ISSUE-KEY>")
jira(operation="create_test_issue", target_issue_key="<JIRA-KEY>", summary="[<JIRA-KEY>] <title>", description="<content>", labels=["AITest"])
jira(operation="link_issues", from_key="<TEST-KEY>", to_key="<JIRA-KEY>", link_type="<LINK-TYPE>")
jira(operation="update_assignee", issue_key="<JIRA-KEY>", assignee_account_id="<ID>")
focus_template(image_path="tests/generated/artifacts/example.png", count=2, units="percent")
image_annotator(image_path="tests/generated/artifacts/example.png", focus_areas=[...])
jira(operation="add_attachment", issue_key="<TEST-KEY>", file_path="tests/generated/artifacts/example-annotated.png")
jira(operation="transition_issue", issue_key="<TEST-KEY>", transition_name="Task Done")
jira(operation="add_comment", issue_key="<TEST-KEY>", comment_body="<execution result summary>")
```

## Integration With Script Generation

- Input to `playwright-generator` should come primarily from the test-card description and the target issue's test-design comment.
- If the comment is updated after the test card has been created, compare the differences and decide whether to update the test card or regenerate the script.
