---
slug: "testing/release-regression-manager"
description: "Generate release-level test cards from Jira release links, and design both card regression and main-flow regression"
---

# Skill: Release Regression Manager

Ensure `workflows/test-artifact-and-jira-conventions.workflow.md` has been loaded. If it has not yet been loaded in the current task, read it first and follow its common Jira writing, card-linking, and evidence conventions.
Ensure `workflows/automation-workflow-playbook.workflow.md` has been loaded. The default release-regression flow, output structure, and Bug linking rules follow that common document; this skill only adds release design and card-landing details.

## Trigger Conditions

- The user provides a Jira release/version link.
- The user asks to `按 release 做回归测试设计`, meaning to design regression testing by release.
- The user asks to `创建一张 release 级测试卡`, meaning to create a release-level test card.

## Goal

Based on a Jira release link, produce one release-level summary test card and one corresponding test cycle, and split the regression design into two layers:

1. Card regression: covers the regression scenarios and steps for each card in the release.
2. Main-flow regression: covers business main flows that span cards, modules, or interfaces.

## Execution Steps

1. First call `jira(operation="get_release_scope", version_id="<versionId>")` to read the release metadata and the issue list within the release; preserve the release link, version id, JQL, and total issue count. Note: `version_id` and `cycle_project_id` are Jira **numeric IDs**, not names — the Jira tool has no discovery operation to look them up by name, so ask the user for the numeric IDs when they are not already known.
2. Quickly classify each issue in the release as directly designable, requiring more Git/code confirmation, or currently untestable.
3. Create a release-level summary test card. Suggested title: `[AI test][Release <PROJECT>-<VERSION-ID>] <release name> regression summary`.
4. Create the corresponding test cycle. Suggested name: `[AI test][Cycle Release <PROJECT>-<VERSION-ID>] <release name> SIT`.
5. The summary test card description must include at least these sections:
   - Release Link
   - Release Metadata
   - Release Test Cycle
   - Release Scope Summary
   - Card Regression Coverage
   - Untestable Cards
   - Main Flow Regression
   - Evidence And Recording Rules
   - Bug Linking Rules
6. For each testable issue in the release, generate one cycle-ready card-regression entry that retains at least: issue key, issue link, test scenario, test steps, execution steps, involved API/page/object, and expected result. Keep this complete execution detail in the test cycle or structured artifact; Jira summary prose may point to it rather than duplicating every parameter.
7. Write `测试步骤` and `执行步骤` separately, following the SIT-style structure as closely as possible:
   - `测试步骤` means the test steps section and should emphasize prerequisites, inputs, actions, and checkpoints.
   - `执行步骤` means the execution steps section and should emphasize the concrete environment, account, data, evidence ownership, and result-recording method for the current run.
8. If an issue is currently untestable, it must be placed in the `Untestable Cards` section with a clear reason, for example: no usable entry point, environment data cannot be created, a dependency is not deployed, missing permission, or insufficient requirement information.
9. The main-flow regression section must not simply restate the card list. It must separately design cross-card main-flow scenarios and steps, such as primary status transitions, document/notification chains, approval chains, and external-system interactions.
10. During execution, UI scenarios should record real system video by default, with key screenshots preferably as annotated images. API-only and file-only scenarios should preserve their applicable non-visual evidence, such as request/response or input/output files, and must not create video or screenshot requirements unless they actually involve a system UI. For UI scenarios, video, raw screenshots, and annotated screenshots must be assigned clearly in both the test steps and the execution steps.
11. If card regression finds a Bug, then after creating/updating the Bug it must be linked to:
   - the current release test card
   - the corresponding original Jira card
12. If main-flow regression finds a Bug, then after creating/updating the Bug it must only be linked to the current release test card; do not automatically link it to an uncertain original card.
13. In the execution-result comment, write a concise business status and outcome for each scenario, its business impact, Bug status, next action, and scenario-owned evidence references. Keep the full step-by-step execution contract, assertion details, and long logs in the test cycle or execution artifacts; do not default to pasting them into Jira prose.

## Output Constraints

- The release-level summary test card is a summary card; the test cycle is the execution container. By default, do not create a separate Jira test card for every issue in the release unless the user explicitly asks for that.
- For each testable card, produce at least one cycle-ready entry, and that entry must include both `测试步骤` and `执行步骤`.
- `Card Regression Coverage` must cover all testable cards. `Untestable Cards` must cover all currently untestable cards. Together they should equal the release issue list.
- The summary card description should be stable and concise: release scope, business regression scenarios, expected outcomes, coverage, and links to the test cycle and assets. The test cycle should carry the complete per-card execution entries. The comment should use Business Summary + Minimal Execution Contract to record status, business result, impact, evidence, Bug, and next action; do not default to full technical execution output.
- Every card-regression entry must include the original Jira card link. Main-flow regression must include at least the release test card link and the release link.
- Video, screenshot, and annotated-image names must reflect the release, case id, and scenario meaning, and must map one-to-one to the test steps.

## Recommended Tool Calls

```json
jira(operation="get_release_scope", version_id="<versionId>")
jira(operation="create_issue", project_key="<PROJECT-KEY>", summary="[AI test][Release <PROJECT>-<VERSION-ID>] <release name> regression summary", issue_type="Test", labels=["AITest", "release-regression"], description="<content>")
jira(operation="create_test_cycle", cycle_name="[AI test][Cycle Release <PROJECT>-<VERSION-ID>] <release name> SIT", cycle_project_id="<projectId>", version_id="<versionId>", description="<content>")
jira(operation="add_comment", issue_key="<TEST-KEY>", comment_body="<execution result>")
jira(operation="add_attachment", issue_key="<TEST-KEY>", file_path="tests/generated/artifacts/<release>/<case>-<scenario>.webm")
```
