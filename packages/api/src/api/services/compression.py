"""Manual conversation compression — summarize early history and persist the result.

The user explicitly triggers this from the chat UI. Unlike the automatic
pre-turn compression in agent_core.agent (in-memory only), this path rewrites
the messages table: superseded early rows are deleted and replaced by a
summary marker pair, so future turns and the UI both see the compressed
history.
"""
from __future__ import annotations

import asyncio
import json
import logging

from sqlalchemy import delete as sa_delete, select, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from agent_core.compressor import (
    RECENT_TURNS_KEEP,
    SUMMARY_PROMPT,
    build_summary_pair,
    format_early_history,
    split_early_recent,
)
from agent_core.providers.base import Message

from api.models.conversation import Conversation, Message as DbMessage

_log = logging.getLogger("agents_universe.compression")


class CompressionError(Exception):
    """User-facing compression failure with an HTTP status code."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _to_agent_message(row: DbMessage) -> Message:
    """Convert a DB message row to the agent-core Message shape."""
    tool_calls = None
    if row.tool_calls:
        try:
            tool_calls = json.loads(row.tool_calls)
        except (ValueError, TypeError):
            pass
    return Message(role=row.role, content=row.content or "", tool_calls=tool_calls)


async def _resolve_provider(db: AsyncSession, user_id: str):
    """Pick the user's model for summarization and build a provider.

    Resolution order mirrors episodic_service: first UserModelConfig with an
    API key → system default → legacy user_api_keys. Raises CompressionError
    (400) when no usable model exists.
    """
    from api.config import get_settings
    from api.models.user import UserApiKey, UserModelConfig, UserTierModel
    from api.services.token_vault import decrypt

    settings = get_settings()

    config_result = await db.execute(
        select(UserModelConfig)
        .where(
            UserModelConfig.user_id == user_id,
            UserModelConfig.encrypted_key.isnot(None),
        )
        .order_by(UserModelConfig.sort_order)
        .limit(1)
    )
    mc = config_result.scalar_one_or_none()
    if mc:
        if mc.provider == "azure_openai" and not (mc.base_url or "").strip():
            raise CompressionError(400, "Azure OpenAI 模型缺少端点（Base URL），无法用于压缩。")
        api_key = decrypt(mc.encrypted_key, mc.user_id)
        cred: dict = {
            "api_key": api_key,
            "ssl_verify": settings.llm_ssl_verify,
            "model": mc.model_id,
        }
        if mc.provider == "azure_openai":
            cred["endpoint"] = (mc.base_url or "").strip()
        elif mc.base_url:
            cred["base_url"] = mc.base_url.strip()
            cred["url_mode"] = mc.url_mode
        from agent_core.providers.registry import get_provider

        return get_provider(mc.provider, cred)

    # System default fallback
    if settings.system_default_model_id and settings.system_default_api_key:
        cred = {
            "api_key": settings.system_default_api_key,
            "ssl_verify": settings.llm_ssl_verify,
            "model": settings.system_default_model_id,
        }
        if settings.system_default_base_url:
            cred["base_url"] = settings.system_default_base_url
            cred["url_mode"] = "base_url"
        from agent_core.providers.registry import get_provider

        return get_provider("openai", cred)

    # Legacy fallback: user_api_keys + user_tier_models (pre-migration users)
    legacy_result = await db.execute(
        select(UserApiKey).where(UserApiKey.user_id == user_id).limit(1)
    )
    legacy_key_row = legacy_result.scalar_one_or_none()
    if legacy_key_row:
        if legacy_key_row.provider == "azure_openai":
            raise CompressionError(400, "旧的 Azure OpenAI 凭据缺少端点，无法用于压缩。")
        api_key = decrypt(legacy_key_row.encrypted_value, user_id)
        tier_result = await db.execute(
            select(UserTierModel)
            .where(
                UserTierModel.user_id == user_id,
                UserTierModel.provider == legacy_key_row.provider,
            )
            .limit(1)
        )
        tier_row = tier_result.scalar_one_or_none()
        model = tier_row.model_id if tier_row else _default_model(legacy_key_row.provider)
        cred = {
            "api_key": api_key,
            "ssl_verify": settings.llm_ssl_verify,
            "model": model,
        }
        from agent_core.providers.registry import get_provider

        return get_provider(legacy_key_row.provider, cred)

    raise CompressionError(400, "未配置可用模型，无法压缩。请到 Settings → AI Models 添加模型。")


def _default_model(provider: str) -> str:
    defaults = {
        "anthropic": "claude-haiku-4-5-20251001",
        "openai": "gpt-4o-mini",
    }
    return defaults.get(provider, "gpt-4o-mini")


async def compress_conversation(
    db: AsyncSession,
    conversation_id: str,
    user_id: str,
) -> dict:
    """Summarize the early history with the LLM and persist the result.

    Returns {"summary", "deleted_count", "kept_count"}. The caller queries
    the remaining messages afterwards. Raises CompressionError for any
    user-facing failure; on LLM failure nothing is deleted.
    """
    result = await db.execute(
        select(DbMessage)
        .where(DbMessage.conversation_id == conversation_id)
        .order_by(DbMessage.sequence_num)
    )
    rows = result.scalars().all()

    if len(rows) <= RECENT_TURNS_KEEP:
        raise CompressionError(409, "会话太短，无需压缩。")

    agent_messages = [_to_agent_message(r) for r in rows]
    _, recent_msgs = split_early_recent(agent_messages)

    # Retained rows are the suffix of `rows` matching the popped recent slice
    # (popped leading tool messages get compressed away with the rest).
    kept_count = len(recent_msgs)
    boundary = rows[-kept_count - 1].sequence_num if kept_count > 0 else rows[-1].sequence_num

    early_text = format_early_history(agent_messages[:-RECENT_TURNS_KEEP])
    if not early_text:
        raise CompressionError(409, "会话没有可压缩的内容。")

    provider = await _resolve_provider(db, user_id)
    summary_messages = [
        Message(role="system", content=SUMMARY_PROMPT),
        Message(role="user", content=f"Conversation to summarize:\n\n{early_text}"),
    ]

    # Fail-safe: a manual compression is destructive — never delete the early
    # rows if the summary could not be produced.
    try:
        async with asyncio.timeout(30):
            response = await provider.complete(summary_messages, tools=None)
        summary = (response.message.content or "").strip() or "Previous conversation context unavailable."
    except Exception:
        _log.warning("Manual compression failed for conversation %s", conversation_id, exc_info=True)
        raise CompressionError(502, "压缩失败，请重试。")

    # Persist under the conversation row lock (serializes sequence_num
    # assignment, same pattern as websocket/handlers.py).
    await db.execute(
        select(Conversation.conversation_id)
        .where(Conversation.conversation_id == conversation_id)
        .with_for_update()
    )
    await db.execute(
        sa_delete(DbMessage).where(
            DbMessage.conversation_id == conversation_id,
            DbMessage.sequence_num <= boundary,
        )
    )
    # The summary pair must read FIRST in history order (matching the in-memory
    # compress_history layout: [summary, ack] + recent) — shift the retained
    # rows up and insert the pair at the freed positions.
    pair = build_summary_pair(summary)
    await db.execute(
        sa_update(DbMessage)
        .where(DbMessage.conversation_id == conversation_id)
        .values(sequence_num=DbMessage.sequence_num + len(pair))
    )
    for i, m in enumerate(pair):
        db.add(DbMessage(
            conversation_id=conversation_id,
            role=m.role,
            content=m.content,
            sequence_num=boundary + 1 + i,
        ))
    await db.commit()

    return {
        "summary": summary,
        "deleted_count": len(rows) - kept_count,
        "kept_count": kept_count,
    }
