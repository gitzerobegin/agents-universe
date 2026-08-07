"""Regression tests for task-mode tool-call message history."""
from __future__ import annotations

import json

from agent_core.agent import Agent
from agent_core.providers.base import Message


def _plan_call(call_id: str = "call_plan") -> Message:
    return Message(
        role="assistant",
        content="",
        tool_calls=[{
            "id": call_id,
            "type": "function",
            "function": {
                "name": "plan_task",
                "arguments": json.dumps({"goal": "Test", "tasks": []}),
            },
        }],
    )


def test_task_messages_acknowledge_plan_tool_call_before_task_prompt():
    messages = [Message(role="user", content="Implement the feature"), _plan_call()]

    task_messages = Agent._build_task_messages(messages, "call_plan", "Update the API")

    assert [message.role for message in task_messages] == ["user", "assistant", "tool", "user"]
    assert task_messages[-2].name == "plan_task"
    assert task_messages[-2].tool_call_id == "call_plan"
    assert json.loads(task_messages[-2].content)["status"] == "accepted"
    assert task_messages[-1].content == "Execute this task: Update the API"


def test_task_message_history_has_no_pending_plan_tool_call():
    task_messages = Agent._build_task_messages(
        [Message(role="user", content="Implement the feature"), _plan_call("call_123")],
        "call_123",
        "Update the API",
    )

    history, pending_tool_ids = Agent._history_tool_call_summary(task_messages)

    assert history == "user -> assistant[plan_task] -> tool[plan_task] -> user"
    assert pending_tool_ids == []


def test_task_message_history_preserves_other_pending_tool_calls():
    messages = [
        Message(role="user", content="Implement the feature"),
        Message(
            role="assistant",
            content="",
            tool_calls=[
                _plan_call("call_plan").tool_calls[0],
                {
                    "id": "call_other",
                    "type": "function",
                    "function": {"name": "filesystem", "arguments": "{}"},
                },
            ],
        ),
    ]

    _, pending_tool_ids = Agent._history_tool_call_summary(
        Agent._build_task_messages(messages, "call_plan", "Update the API")
    )

    assert pending_tool_ids == ["call_other"]
