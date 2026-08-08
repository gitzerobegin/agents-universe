---
slug: "knowledge-ingestion"
description: "Ingest content from a URL into the current project's knowledge base"
triggers:
  - "ingest this URL"
  - "add this page to knowledge"
  - "把这个页面加入知识库"
tools:
  - web_fetch
  - knowledge_rw
---

# Workflow: Knowledge Ingestion

## Goal
Fetch content from a given URL, structure it as a knowledge Markdown file, and index it.

## Inputs Required
- `url` — the URL to ingest

## Steps

### Step 1 — Fetch content
Use `web_fetch` to retrieve the URL content.
If the content-type is not text/html or text/plain, inform the user and stop.

### Step 2 — Determine category and slug
Based on the content, decide:
- Is this business/process documentation? → `domain/`
- Is this API/technical documentation? → `technical/`
- Is this a how-to or procedure? → `skills/`

Generate a descriptive kebab-case slug.

### Step 2.5 — Hierarchy placement (MANDATORY for API content)

**For Swagger/OpenAPI/API documentation content:**

This is NOT optional. You MUST create a two-level structure:
1. Update `api-map.md` with the service catalog (endpoint list, one-line summaries only)
2. Create one detail file per service at `technical/api/{service-slug}.md` with:
   - `knowledge_level: detail` in frontmatter
   - `parent: "technical/api-map"`
   - Full request/response schemas, error codes, parameter details
3. Update `api-map.md` frontmatter `children` to list all child slugs
4. Add `[[technical/api/{service-slug}]]` cross-references in `api-map.md` body

If the detail files already exist (relearn/refresh scenario), UPDATE them with fresh data.

**For other content:**

1. Use `knowledge_rw(operation="list", category="<determined-category>", root_only=true)` to check if an index file already exists for this topic area.
2. If an existing index covers this content's topic:
   - Set `knowledge_level: detail` in frontmatter
   - Set `parent` to the index file's slug
   - Choose a child slug under the index (e.g., `technical/api/new-endpoint`)
   - After writing, update the parent index's `children` list to include the new slug
3. If no index exists but the content is large (> 2000 words) or covers multiple distinct sub-topics:
   - Split into an index file + detail files following the index format in `knowledge-manager.md` "Hierarchy Management" section
4. Otherwise, create a flat file with `knowledge_level: auto` (default behavior).

### Step 3 — Check for duplicates
Use `knowledge_rw` list to see if a similar file already exists.
If yes, ask the user: "A similar file `{slug}` already exists. Update it or create new?"

### Step 4 — Structure the content
Apply the `knowledge/knowledge-manager` skill conventions to format the raw content into
a proper Markdown knowledge file with:
- Valid frontmatter (slug, title, category, tags)
- Hierarchy fields if applicable (knowledge_level, parent, children, summary)
- Clear section headers
- Cross-links to related knowledge (`[[slug]]`)
- Gap annotations for missing information

### Step 5 — Write the file
Use `knowledge_rw` write operation with:
- `slug`: the determined slug
- `content`: the structured Markdown
- `change_summary`: "Ingested from {url}"

### Step 6 — Verify indexing
The `knowledge_rw` write operation automatically triggers reindex — no separate call needed.
Use `knowledge_rw(operation="list", category="<category>")` to confirm the new file appears and check its completeness score.

## Success Criteria
- File written to `projects/{ws}/{proj}/knowledge/{category}/`
- Completeness score ≥ 40 (amber or above)
- At least 1 cross-link present
- No duplicate content

## Error Handling
- URL unreachable → inform user, stop
- Content too large (> 10,000 words) → chunk into multiple files named `{slug}-part-{n}`
- Duplicate slug → merge or rename (ask user)
