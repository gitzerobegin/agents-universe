"""WebSocket connection manager."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import WebSocket

_log = logging.getLogger("agents_universe.ws")


class ConnectionManager:
    """Manages active WebSocket connections keyed by conversation_id."""

    def __init__(self) -> None:
        self._connections: dict[str, WebSocket] = {}
        self._abort_events: dict[str, asyncio.Event] = {}
        self._sessions: dict[str, Any] = {}  # ConversationSession keyed by conversation_id
        self._session_memories: dict[str, list[dict]] = {}  # Ephemeral session notes per conversation
        self._lock = asyncio.Lock()

    async def connect(self, conversation_id: str, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._connections[conversation_id] = ws
            self._abort_events[conversation_id] = asyncio.Event()

    async def disconnect(self, conversation_id: str, ws: WebSocket | None = None) -> None:
        """Remove a connection unless a newer socket has replaced it."""
        async with self._lock:
            if ws is not None and self._connections.get(conversation_id) is not ws:
                return
            self._connections.pop(conversation_id, None)
            self._abort_events.pop(conversation_id, None)
            self._sessions.pop(conversation_id, None)
            self._session_memories.pop(conversation_id, None)

    async def send(self, conversation_id: str, data: dict[str, Any]) -> None:
        async with self._lock:
            ws = self._connections.get(conversation_id)
        if ws:
            try:
                await ws.send_json(data)
            except Exception as e:
                _log.warning("Failed to send to %s: %s", conversation_id, e)
                # Only disconnect if this ws is still the registered one;
                # a reconnect may have already replaced it.
                async with self._lock:
                    if self._connections.get(conversation_id) is ws:
                        self._connections.pop(conversation_id, None)
                        self._abort_events.pop(conversation_id, None)
                # Explicitly close so the TCP connection doesn't linger until timeout
                try:
                    await ws.close(code=1011)
                except Exception:
                    _log.debug("WebSocket close() failed during disconnect for %s", conversation_id)

    def register_session(self, conversation_id: str, session: Any) -> None:
        self._sessions[conversation_id] = session

    def get_session(self, conversation_id: str) -> Any | None:
        return self._sessions.get(conversation_id)

    def deregister_session(self, conversation_id: str) -> None:
        self._sessions.pop(conversation_id, None)

    def get_abort_event(self, conversation_id: str) -> asyncio.Event | None:
        return self._abort_events.get(conversation_id)

    def signal_abort(self, conversation_id: str) -> None:
        event = self._abort_events.get(conversation_id)
        if event:
            event.set()

    def reset_abort(self, conversation_id: str) -> None:
        event = self._abort_events.get(conversation_id)
        if event:
            event.clear()

    # --- Session memory (ephemeral, in-memory only) ---

    def get_session_memories(self, conversation_id: str) -> list[dict]:
        return self._session_memories.get(conversation_id, [])

    def add_session_memory(self, conversation_id: str, note: str, timestamp: float) -> None:
        notes = self._session_memories.setdefault(conversation_id, [])
        if len(notes) >= 20:
            notes.pop(0)
        notes.append({"note": note, "timestamp": timestamp})


manager = ConnectionManager()
