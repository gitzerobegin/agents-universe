"""Task complexity assessment — determines which model tier to use."""
from __future__ import annotations

import re
from enum import Enum


class ComplexityTier(str, Enum):
    LOW = "low"
    MID = "mid"
    HIGH = "high"


# Keywords suggesting high-complexity planning.
# ASCII words use \b word boundaries; Chinese words are matched as substrings
# (Chinese has no whitespace word boundaries).
_HIGH_KEYWORDS_ASCII = re.compile(
    r"\b(plan|design|architect|analyze|refactor|migrate|comprehensive|thorough)\b",
    re.IGNORECASE,
)
_HIGH_KEYWORDS_CJK = re.compile(r"(每|全部|分析|设计|规划|全面|重构|迁移)")  # no \b needed

# Keywords suggesting simple lookups
_LOW_KEYWORDS = re.compile(
    r"\b(what is|what's|who is|list|show|display|simple|quick|brief|是什么|列出|显示)\b",
    re.IGNORECASE,
)


def assess_complexity(
    user_message: str,
    history_length: int = 0,
    tool_names_in_context: list[str] | None = None,
) -> ComplexityTier:
    """Rule-based complexity assessment.

    Returns LOW, MID, or HIGH based on message content and context.
    No LLM call — fast, deterministic, always runs on model_low equivalent.
    """
    tool_names = tool_names_in_context or []
    msg_len = len(user_message.split())
    # For CJK-dominant text, use character count as proxy for message length
    msg_complexity = msg_len if msg_len > 3 else len(user_message)

    # HIGH: long message + multiple tools + planning keywords
    heavy_tools = {"browser_playwright", "code_executor", "sql_query", "shell", "image_annotator"}
    has_heavy_tools = bool(heavy_tools & set(tool_names))
    has_high_keywords = bool(
        _HIGH_KEYWORDS_ASCII.search(user_message)
        or _HIGH_KEYWORDS_CJK.search(user_message)
    )

    if has_heavy_tools:
        return ComplexityTier.HIGH
    if has_high_keywords and (msg_complexity > 5 or len(tool_names) >= 2):
        return ComplexityTier.HIGH
    if msg_complexity > 100 and len(tool_names) >= 3:
        return ComplexityTier.HIGH

    # LOW: short message + no tools + simple keywords
    if msg_complexity <= 30 and not tool_names and _LOW_KEYWORDS.search(user_message):
        return ComplexityTier.LOW

    # MID: everything else
    return ComplexityTier.MID
