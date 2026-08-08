---
slug: "system/framework-overview"
title: "Agents Universe Framework Overview"
category: "system"
tags: ["architecture", "overview", "getting-started"]
---

# Agents Universe Framework Overview

## What This Framework Does

Agents Universe is an enterprise AI agent framework that:
- Runs AI agents inside Linux containers
- Connects to multiple LLM providers (Azure OpenAI, OpenAI, Google Gemini, Anthropic Claude)
- Routes tasks to the right model tier based on complexity
- Manages per-project knowledge with on-demand context loading
- Provides a Codex-style web UI for interacting with agents

## Core Components

### Agent (agent.py)
The orchestrator. Runs in two modes:
- **Chat mode**: Single LLM call, streams response
- **Task mode**: Calls `plan_task` tool to generate task list, then executes each task sequentially

### LLM Provider (providers/)
Abstract interface for all LLM providers. Each agent has three configured models:
- `model_low` — fast, cheap (Haiku, gpt-4o-mini, Gemini Flash)
- `model_mid` — balanced (Sonnet, gpt-4o, Gemini Pro)
- `model_high` — powerful (Opus, o1, Gemini Ultra)

### Knowledge Loader (knowledge/loader.py)
On-demand context injection. For each user message:
1. Embeds the message
2. Queries knowledge_metadata by cosine similarity (scoped to current project)
3. Re-ranks by recency, category intent, cross-reference popularity
4. Loads top files within token budget

### Tool Registry (tools/)
8 built-in tools: `filesystem`, `web_fetch`, `browser_playwright`, `code_executor`,
`knowledge_rw`, `sql_query`, `shell`, `planner`, `image_annotator`.

### Skill System (skills/)
Skills are Markdown files loaded on-demand. Four types:
- `guidance` — LLM instructions
- `template` — code/content templates
- `executable` — runnable code blocks
- `composite` — chains other skills

### Workflow System (workflows/)
Same format as skills. Files end in `.workflow.md`. Agent reads and follows instructions — no separate execution engine.

## Memory Tiers (L0–L7)

| Tier | Name | Scope | Storage |
|---|---|---|---|
| L0 | In-Context | Current turn | LLM window |
| L1 | Scratchpad | Current task | In-memory |
| L2 | Session | Login session × project | Redis |
| L3 | Personal | User-scoped persistent | DB |
| L4 | Episodic | Auto-summarized sessions | DB |
| L5 | Project Knowledge | Project-shared | Markdown + DB |
| L6 | Workspace Knowledge | Workspace-shared | Markdown + DB |
| L7 | Global System | All users, read-only | Markdown |

## Project Isolation

All knowledge, conversations, memories, and scripts are strictly scoped to a project.
Switching projects clears all session state. No cross-project data leakage.

## Related Knowledge

- [[system/tool-reference]] — details on each built-in tool
- [[system/skill-authoring-guide]] — how to write skills and workflows
- [[technical/db-schema]] — full database schema
