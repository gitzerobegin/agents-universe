"""Skill and Workflow Markdown loader."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import frontmatter


@dataclass
class SkillDefinition:
    slug: str
    skill_type: str  # guidance | template | executable | composite
    description: str
    triggers: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    mixins: list[str] = field(default_factory=list)
    inputs: list[dict] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)  # for composite
    body: str = ""  # full markdown body (instructions)
    execution_code: str | None = None  # extracted from ## Execution code block
    file_path: str = ""


_CODE_BLOCK_RE = re.compile(
    r"##\s+Execution\s*\n+```(\w+)\n(.*?)```",
    re.DOTALL | re.IGNORECASE,
)
_MIXIN_INCLUDE_RE = re.compile(r"\[\[(_mixins/[^\]]+)\]\]")


def load_skill(file_path: str | Path, mixin_dir: str | Path | None = None) -> SkillDefinition:
    """Parse a skill or workflow Markdown file into a SkillDefinition."""
    path = Path(file_path)
    post = frontmatter.load(str(path))
    meta = post.metadata
    body = post.content

    # Extract executable code block if present
    execution_code = None
    code_match = _CODE_BLOCK_RE.search(body)
    if code_match:
        execution_code = code_match.group(2).strip()

    # Inline mixins if mixin_dir is provided
    if mixin_dir and meta.get("mixins"):
        for mixin_slug in meta["mixins"]:
            mixin_path = Path(mixin_dir) / f"{mixin_slug.removeprefix('_mixins/')}.md"
            if mixin_path.exists():
                mixin_post = frontmatter.load(str(mixin_path))
                body = body + f"\n\n---\n{mixin_post.content}"

    return SkillDefinition(
        slug=meta.get("slug", path.stem),
        skill_type=meta.get("type", "guidance"),
        description=meta.get("description", ""),
        triggers=meta.get("triggers", []),
        tools=meta.get("tools", []),
        mixins=meta.get("mixins", []),
        inputs=meta.get("inputs", []),
        steps=meta.get("steps", []),
        body=body,
        execution_code=execution_code,
        file_path=str(path),
    )


def load_skills_from_dir(
    skills_dir: str | Path,
    mixin_dir: str | Path | None = None,
    recursive: bool = True,
) -> list[SkillDefinition]:
    """Load all skills from a directory (optionally recursive)."""
    root = Path(skills_dir)
    if not root.exists():
        return []

    pattern = "**/*.md" if recursive else "*.md"
    skills = []
    for md_file in sorted(root.glob(pattern)):
        if md_file.name.startswith("_"):
            continue  # skip mixins and private files
        try:
            skill = load_skill(md_file, mixin_dir=mixin_dir)
            skills.append(skill)
        except Exception as e:
            import logging
            logging.getLogger("agent_core").warning("Failed to load skill %s: %s", md_file.name, e)
    return skills
