"""Tests for the manual conversation compression endpoint."""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from api.models.conversation import Conversation, Message as DbMessage


def _make_messages(conversation_id: str, count: int) -> list[DbMessage]:
    msgs = []
    for i in range(count):
        role = "user" if i % 2 == 0 else "assistant"
        msgs.append(DbMessage(
            conversation_id=conversation_id,
            role=role,
            content=f"message {i} content " * 20,
            sequence_num=i + 1,
        ))
    return msgs


class StubProvider:
    def __init__(self, summary: str = "summary of earlier conversation"):
        self._summary = summary

    async def complete(self, messages, tools=None):
        return SimpleNamespace(message=SimpleNamespace(content=self._summary))


async def _seed_conversation(db, project, message_count: int = 20):
    conv = Conversation(
        project_id=project.project_id,
        user_id="test-user",
        token_budget=128000,
    )
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    for m in _make_messages(str(conv.conversation_id), message_count):
        db.add(m)
    await db.commit()
    return conv


@pytest.mark.asyncio
async def test_compress_success(client, db, make_project, monkeypatch):
    project = await make_project()
    conv = await _seed_conversation(db, project, message_count=20)

    import api.services.compression as compression_service

    async def _fake_resolve(db_, user_id):
        return StubProvider()

    monkeypatch.setattr(compression_service, "_resolve_provider", _fake_resolve)

    resp = await client.post(f"/api/conversations/{conv.conversation_id}/compress")
    assert resp.status_code == 200, resp.text

    data = resp.json()
    assert data["deleted_count"] == 12
    assert data["kept_count"] == 8
    assert "summary of earlier conversation" in data["summary"]

    # Response messages: summary pair first, then the 8 retained messages
    messages = data["messages"]
    assert len(messages) == 10
    assert messages[0]["role"] == "user"
    assert "[Earlier conversation summary" in messages[0]["content"]
    assert messages[1]["role"] == "assistant"
    assert messages[2]["content"].startswith("message 12 content")
    assert [m["sequence_num"] for m in messages] == list(range(13, 23))

    # DB now holds exactly the same 10 rows
    result = await db.execute(
        DbMessage.__table__.select().where(
            DbMessage.conversation_id == str(conv.conversation_id)
        )
    )
    rows = result.scalars().all()
    assert len(rows) == 10


@pytest.mark.asyncio
async def test_compress_too_short(client, db, make_project, monkeypatch):
    project = await make_project()
    conv = await _seed_conversation(db, project, message_count=5)

    import api.services.compression as compression_service

    monkeypatch.setattr(
        compression_service,
        "_resolve_provider",
        lambda db_, user_id: StubProvider(),
    )

    resp = await client.post(f"/api/conversations/{conv.conversation_id}/compress")
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_compress_rejects_running_agent(client, db, make_project, monkeypatch):
    from api.websocket.manager import manager as ws_manager

    project = await make_project()
    conv = await _seed_conversation(db, project, message_count=20)

    monkeypatch.setattr(ws_manager, "is_session_active", lambda cid: True)

    resp = await client.post(f"/api/conversations/{conv.conversation_id}/compress")
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_compress_llm_failure_leaves_history_intact(client, db, make_project, monkeypatch):
    project = await make_project()
    conv = await _seed_conversation(db, project, message_count=20)

    import api.services.compression as compression_service

    class FailingProvider:
        async def complete(self, messages, tools=None):
            raise RuntimeError("llm down")

    async def _failing_resolve(db_, user_id):
        return FailingProvider()

    monkeypatch.setattr(compression_service, "_resolve_provider", _failing_resolve)

    resp = await client.post(f"/api/conversations/{conv.conversation_id}/compress")
    assert resp.status_code == 502

    result = await db.execute(
        DbMessage.__table__.select().where(
            DbMessage.conversation_id == str(conv.conversation_id)
        )
    )
    rows = result.scalars().all()
    assert len(rows) == 20
