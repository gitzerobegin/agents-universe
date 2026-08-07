---
slug: "generation/playwright-generator"
description: "Convert structured test cases into executable Playwright scripts"
---

# Skill: Playwright Generator

Ensure `workflows/test-artifact-and-jira-conventions.workflow.md` is loaded. If it is not yet loaded for the current task, read it first and follow its shared Jira writing, card-linking, and evidence rules.

## Triggers

- The orchestration flow enters the `generate-spec` stage.
- A `TestDesignResult` already exists.

## Generation Principles

1. Each case maps to one `test()` block.
2. The generated spec filename under `tests/**` must append a concise English suffix after the issue key: `{issue-key}-{case.fileNameEnglishDescription}.spec.ts`. This rule is for test case filenames only, not Jira card titles or Playwright `test(...)` titles.
3. Use `test.describe()` to group by issue key.
4. Import the framework runtime wrapper (`runGeneratedCase`) by default.
5. Use Playwright annotations to record the Jira key and case id.
6. Wrap page operations from the steps in `test.step()`.
7. Prefer selectors based on role, label, or text, and avoid CSS classes.

## Selector Strategy (Reference Knowledge)

Read `knowledge/{project}/ui-patterns.md`. If it already records a commonly used selector pattern for the page, reuse it directly:

```typescript
// ui-patterns.md record: on the order page, the submit button uses the Chinese UI label `提交订单`
await page.getByRole('button', { name: '提交订单' }).click();
```

If knowledge does not contain the selector yet, generate a TODO comment:

```typescript
// TODO: add selector - refer to ui-patterns.md
await page.locator('[data-testid="???"]').click();
```

## Output Location

- File path: `tests/generated/{issue-key}.spec.ts`
- Filenames must be lowercase and joined with `-`.
- Evidence filenames should include `case-id + scenario slug` by default. Do not generate generic names such as `page`, `step`, or `video`.

## Local Execution Command

When validating generated tests, use the `shell` tool to run Playwright:

```json
shell(command="npm run test:<issue-slug> -- --project <project-key> --timeout <milliseconds>", cwd="tests")
```

Run from `tests`, where the project's local `package.json`, `package-lock.json`, and
`playwright.config.ts` are authoritative. The project must declare and install the
local `@playwright/test` package; generated specs import it directly.

Command priority (use the first that applies):
1. `npm run test:<issue-slug>` — preferred; uses the focused script the generator wrote.
2. `npm test -- generated/<spec>.spec.ts` — for any spec without a dedicated script.
3. `npm run typecheck` — verify TypeScript before running.

Do **not** use bare `npx playwright test`: `playwright` (no `/test`) is a different
package that lacks the `test` subcommand. Do not call `./node_modules/.bin/playwright`
directly; the shell tool restricts commands to `npm` and `npx` prefixes.

For focused Playwright debugging, use the project's own Playwright config from the project directory.

## Template Structure

```typescript
import { expect, test } from '@playwright/test';
import { runGeneratedCase, writeLocatorFocusTemplate } from '../../src/orchestration/playwrightRuntime.js';

test.describe('{ISSUE-KEY} {summary}', () => {
  test('{case.title}', async ({ page }, testInfo) => {
    await runGeneratedCase({ page, testInfo, issueKey: '{issue.key}', testCase: generatedCase });
    // expected results / optional evidence helper...
  });
});
```

Runtime helper functions must not be embedded inside `tests/generated`. Generated specs should keep only a thin wrapper and the case steps, while shared runtime logic stays in `src/orchestration`.

## Learning Feedback

If the user manually adjusts selectors or flow after generation, extract those edits and update `ui-patterns.md` so the process forms a positive feedback loop.
