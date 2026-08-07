---
slug: "integration/confluence-reader"
description: "Pull page content from Confluence and convert it into knowledge entries; suitable for single-page learning, knowledge-base page tree traversal, extracting flow / permission / architecture documents, and incrementally merging Confluence content back into the project knowledge directory"
---

# Skill: Confluence Reader

## Trigger Conditions

- The user provided the `--confluence-page` parameter.
- The user provided a Confluence knowledge-base root page rather than a single detail page.
- The current project knowledge is missing necessary background.
- The knowledge contains entries marked as needing updates.
- The user explicitly asks to continue learning Confluence content, for example `继续学 Confluence 里的流程 / 权限 / 架构 / 数据结构`.

## Execution Steps

Use the `confluence` tool for all Confluence API calls. Authentication is handled automatically from user tokens.

**Tool calls:**
```json
confluence(operation="get_pages", page_ids=["<PAGE-ID>"])
confluence(operation="get_pages", page_ids=["<ID-1>", "<ID-2>", "<ID-3>"])
confluence(operation="get_page_tree", root_page_id="<ROOT-PAGE-ID>")
confluence(operation="get_page_tree", root_page_id="<ROOT-PAGE-ID>", include_body=true, max_pages=50)
confluence(operation="search", cql="ancestor=<ROOT-PAGE-ID> and type=page")
```

1. First confirm the learning scope:
   - If the user provides a single-page ID, fetch that page body directly with `confluence(operation="get_pages", page_ids=["<PAGE-ID>"])`.
   - If the user provides a knowledge-base root page, enumerate the page index under that root first with `confluence(operation="get_page_tree", root_page_id="<ROOT-PAGE-ID>")`, then fetch key child pages by topic. Do not pull back the full body of the entire tree at the start.
2. When enumerating the page tree, prefer the stable approach:
   - Use `confluence(operation="get_page_tree", ...)` which internally uses `content/search?cql=ancestor=<rootPageId>`.
   - Do not rely on `/rest/api/content/{id}/descendant/page` by default; in some environments that endpoint returns 500.
3. For page-body fetching, prefer batching page IDs:
   - Pass multiple IDs in a single call: `confluence(operation="get_pages", page_ids=["id1", "id2", "id3"])`.
   - If the user explicitly asks to learn all pages under a root, use `confluence(operation="get_page_tree", root_page_id="...", include_body=true, max_pages=50)`, then extract and merge durable facts.
   - If a single page is too large, fetch only titles/IDs first to build an index, then read key pages in smaller batches.
4. The tool automatically strips HTML tags and converts to clean text with headings and lists preserved.
5. The tool automatically repairs mojibake (latin1→utf8). If content still appears garbled, stop writing that page and mark it for manual confirmation.
6. Extract information in the following dimensions:
   - **Project context**: business goals, user roles, system boundaries
   - **Glossary**: domain terms and abbreviations
   - **UI page map**: page paths and feature-module mappings
   - **Business rules**: validation logic, flow constraints, permission requirements
   - **Permission / role model**: role family, org scope, action/group/system relationships, verified account anchors
   - **Architecture / data-structure anchors**: core services, key tables, and configuration root causes that affect flow branches
   - **Test-related constraints**: environment-specific behaviors, data dependencies, time windows
7. Only write content that is verifiable and valuable for later automation into knowledge:
   - Prefer stable rules, state machines, key fields, accounts, and permission boundaries.
   - For content that does not yet have exact enum names or runtime evidence, mark it explicitly as `inferred` / `partial`; do not present it as a verified fact.
8. Write the extracted results into the corresponding knowledge files, and update multiple files when needed, such as `context.md`, `glossary.md`, `page-map.md`, `test-patterns.md`, `permission-matrix.md`, and `role-matrix.md`.

## Output Format

Write to the corresponding `.md` files under `knowledge/`. On each update, append one line to `history.md` in this format:

```
- {date} | {page-title} | updated {knowledge files}
```

## Deduplication Strategy

- If the knowledge file already contains the same term or rule, merge it instead of appending a duplicate.
- For conflicting content, keep the latest version and annotate the source of the older version.
- Do not copy full Confluence paragraphs directly into knowledge; first compress them into rules, matrices, anchors, or test-guidance statements.
- For knowledge files that are still in a template state, prioritize filling in the minimum usable baseline rather than trying to complete every detail at once.

## Recommended Batch Learning Order

1. Fill `context.md` first: the main business flow, key roles, and system boundaries.
2. Then fill `glossary.md` and `page-map.md`: unify terminology and page entry points.
3. Then fill `test-patterns.md`: convert flow rules into testable design constraints.
4. If you read permission/role documents, then fill `permission-matrix.md` and `role-matrix.md`.
5. If you read architecture/ER/data-dictionary pages, merge stable service and table anchors back into `context.md`.

## Error Handling

- If Confluence is unreachable: tell the user to check credentials and do not write incorrect data.
- If the page body is empty: skip it and record that in history.
- If the root page body itself is empty but child pages have content: do not stop at the root page; continue with the ancestor index plus child-page fetch flow.
- If the descendant API returns 500: switch to `content/search?cql=ancestor=<rootPageId>` and do not repeatedly retry the same failing path.
- If a single page-body fetch is too large and causes buffering or output issues: switch to a two-stage flow of "index first, then fetch targeted page bodies in batches".
- If the fetched content has encoding corruption: try decoding repair first; if it still cannot be fixed, stop writing that page and mark it for manual confirmation.
