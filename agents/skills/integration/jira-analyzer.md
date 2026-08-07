---
slug: "integration/jira-analyzer"
description: "Parse Jira card content and extract acceptance criteria and testable points"
---

# Skill: Jira Analyzer

## Triggers

- The user provides the `--issue` parameter.
- The orchestration flow enters the `load-issue` stage.

## Execution Steps

Use the `jira` tool for all Jira API calls. Authentication is handled automatically from user tokens.

**Tool calls:**
```json
jira(operation="get_issue", issue_key="<JIRA-KEY>")
jira(operation="get_comments", issue_key="<JIRA-KEY>")
jira(operation="get_transitions", issue_key="<JIRA-KEY>")
```

1. Call `jira(operation="get_issue", issue_key="<JIRA-KEY>")` to get issue details.
2. Parse the following from the description:
  - feature description
  - acceptance criteria
  - attached business rules
  - descriptions of related UI elements
3. If the workflow needs existing test-design comments, execution comments, or prior AI notes, call `jira(operation="get_comments", issue_key="<JIRA-KEY>")` and use the latest structurally complete comment as evidence.
4. If status or allowed transition matters, call `jira(operation="get_transitions", issue_key="<JIRA-KEY>")`.
5. Infer test tags from labels and components.
6. Cross-reference the current knowledge:
  - match domain terms from the glossary
  - match involved pages from `page-map`
  - match reusable patterns from `test-patterns`
7. If the task goal is to design test cases or write a Jira comment, also output the following supplemental information:
  - Git commit or PR clues that need further inspection
  - APIs, batch jobs, or downstream systems that are already known or can be inferred from the Jira description
  - interface and module boundaries that still require Git analysis for confirmation

## Output Structure

```json
{
  "key": "QA-123",
  "summary": "...",
  "apis": [
    {
      "name": "POST /api/orders",
      "source": "jira-description",
    "purpose": "Create an order"
    }
  ],
  "gitInvestigationHints": [
    "search commit by QA-123",
    "inspect order controller and service"
  ],
  "testablePoints": [
    {
    "point": "Form submission succeeds",
      "source": "AC-1",
      "relatedKnowledge": ["page-map.md#submit-form"]
    }
  ],
  "suggestedTags": ["smoke", "form"],
  "relatedPages": ["/orders/create"],
  "complexity": "medium"
}
```

## Complexity Assessment

- **low**: single page, no external dependencies, acceptance criteria count <= 3
- **medium**: cross-page behavior or data dependencies
- **high**: third-party integration, concurrency scenarios, or complex permissions

## Relationship To Knowledge

If the card contains terms or page paths that do not exist in knowledge yet, mark them as `knowledge-gap` so `knowledge-manager` can decide later whether to extend the knowledge base.

## Output Constraints

- If Jira text alone is not enough to produce final test cases, state clearly that Git analysis must continue.
- If Jira does not explicitly mention APIs, still list APIs that are pending confirmation from Git or code instead of omitting that field.
- When the result will be handed to `test-designer`, prioritize fields that fit naturally into table columns, such as module, API, risk point, and source.
