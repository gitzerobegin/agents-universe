---
slug: "testing/test-designer"
description: "Design structured, readable test cases by combining project knowledge and Jira cards"
---

# Skill: Test Designer

Ensure `workflows/test-artifact-and-jira-conventions.workflow.md` is loaded. If it is not yet loaded for the current task, read it first and follow its shared Jira writing, card-linking, and evidence rules.
If the current task depends on overall phase order or release-regression context, ensure `workflows/automation-workflow-playbook.workflow.md` is loaded as well.

## Triggers

- The orchestration flow enters the `design-cases` stage.
- Issue-analysis results and project knowledge already exist.

## Design Principles

1. **Coverage dimensions**: main flow -> boundary conditions -> exception paths -> permission scenarios
2. **Automation first**: design only cases that Playwright can execute; skip purely manual checks
3. **UI first**: if a point can be verified directly through UI elements such as pages, lists, details, forms, menus, dialogs, or download results, design it as a UI or UI+integration case first, and prefer the real user entry path plus real clicks over deep-link navigation. Fall back to the system's own API only when there is no UI entry, the UI cannot run stably, or the key assertion cannot be covered there.
4. **DB fallback last**: use the self-adapt DB access service only when both UI and the system's own API are unavailable or insufficient.
5. **Reuse knowledge**: reference verified patterns from `test-patterns.md`
6. **Minimum sufficient set**: do not over-design; each case should validate one clear point
7. **Git-calibrated scope**: absorb Git analysis before designing cases; do not list cases only from Jira text
8. **Preserve execution detail internally**: record each identified API, job, service, key parameter, script input, assertion, and evidence requirement in the structured design and generated test assets; do not require the complete execution contract to be copied into Jira prose.
9. **Business-readable reporting**: when showing results to users or writing them to Jira, lead with the business scenario, outcome, impact, and next action. Keep technical detail available for reproducibility without making Jira readers parse a full JSON payload or long log.
10. **Order follows execution priority**: output main-flow, happy path, and core regression first, then boundary, exception, negative, and corner cases

## Execution Steps

1. Combine inputs: issue-analysis results, project context, and knowledge.
2. Decide first whether each `testablePoint` can be verified directly through the UI. If yes, design a UI case first and anchor the steps on the live entry path a real user would take.
3. If UI is not viable, prefer the system's own API.
4. Only if both are missing or insufficient, design a self-adapt DB access service step and explicitly justify the fallback.
5. Design at least one case for each `testablePoint`.
6. For points with `complexity=high`, add extra boundary and exception cases.
7. Classify the cases as `smoke`, `regression`, or `edge-case`.
8. Fill in the corresponding API, page, job, or data object for each case.
9. Order cases with main-flow priority first and negative or corner cases later.
10. Output structured JSON, and when presenting it externally render it in a structured and readable way. A table, sectional list, or numbered list is acceptable.

## Output Structure

```json
{
  "issue": { "key": "QA-123", "summary": "..." },
  "contextSummary": "Brief background based on project knowledge",
  "cases": [
    {
      "id": "QA-123-C01",
      "title": "Main flow - user successfully submits an order",
      "type": "integration",
      "apiOrObject": ["POST /orders", "order service"],
      "objective": "Verify that an order can be submitted on the happy path",
      "preconditions": ["User is logged in", "Shopping cart is not empty"],
      "steps": [
        "Open the order confirmation page /orders/confirm",
        "Fill in the shipping address",
        "Select a payment method",
        "Click the `提交订单` button (Submit Order)"
      ],
      "expectedResults": ["Order success page is displayed", "Order number is generated"],
      "source": ["jira-description", "git:abc123"],
      "tags": ["smoke", "happy-path"],
      "knowledgeRef": ["page-map.md#order-confirm"]
    }
  ]
}
```

## Presentation Standard

When test cases are shown directly to the user or written to a Jira comment, use a readable Business Summary + Minimal Execution Contract. The structured design and generated test assets remain the source of the complete execution contract; Jira prose does not need to reproduce every parameter or long payload.

- Case ID
- Type
- Scenario
- Related Jira issue link
- Preconditions
- Object/API
- Test steps
- Expected results
- Source
- Priority

Constraints:

- `Object/API` must not be empty. If the interface is not yet confirmed, write `Pending confirmation from Git/code`.
- `Source` must include at least one of Jira, Git, or knowledge.
- For backend stories or batch tasks, prefer API, job, or DB-oriented cases instead of forcing UI cases.
- If an acceptance point can be stably observed through the UI, design it as a UI or UI+integration case first instead of defaulting to pure API.
- For UI-ready cases, the default step style is `login -> select company/context -> open the visible menu or button -> interact -> assert`. Do not default to direct route opening unless the case is explicitly checking direct-route denial or there is no reachable UI entry.
- If both UI and product API are unavailable and a self-adapt DB access service call is unavoidable, wrap the affected Jira-ready step lines in Jira wiki red markup: `{color:red}[SELF-ADAPT-DB] ...{color}`.
- Within the same priority, the default order should be main flow or core regression -> boundary conditions -> negative or exception -> corner case.
- The formatting goal is that users and Jira readers can follow it at a glance. If a table becomes hard to read because of line wrapping, long steps, or JSON code blocks, use a sectional list or numbered list instead.

## Feedback Into Knowledge

If new UI patterns or testing lessons are found during design, record them in the `designInsights` field so `knowledge-manager` can later write them into `test-patterns.md`.
