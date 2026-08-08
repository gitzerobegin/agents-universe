"""Google Gemini provider."""
from __future__ import annotations

import json
import uuid
from typing import AsyncIterator

import google.generativeai as genai

from .base import (
    CompletionResult,
    LLMProvider,
    Message,
    StopReason,
    StreamChunk,
    ToolDefinition,
)

def _context_window(model: str) -> int:
    m = model.lower()
    if "ultra" in m:
        return 32_768
    # All Gemini 1.5+ and 2.x+ models have 1M context
    return 1_048_576


class GoogleGeminiProvider(LLMProvider):
    """Google Gemini via google-generativeai SDK.

    Note: genai.configure() sets process-global API key. To support multiple
    keys in one process, we re-configure before each call via _ensure_configured().
    """

    def __init__(self, api_key: str, model: str = "gemini-1.5-flash", base_url: str | None = None, url_mode: str = "base_url") -> None:
        self._api_key = api_key
        self._model_name = model
        self._base_url = base_url
        self._url_mode = url_mode

    def _ensure_configured(self) -> None:
        """Re-apply this instance's API key (and optional endpoint) before making a call."""
        import os
        kwargs: dict = {"api_key": self._api_key, "transport": "rest"}
        if self._base_url:
            from google.api_core import client_options as co
            kwargs["client_options"] = co.ClientOptions(api_endpoint=self._base_url)
        # Clear proxy env vars so the REST transport doesn't route through corporate proxy
        proxy_keys = ['HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy']
        saved = {k: os.environ.pop(k) for k in proxy_keys if k in os.environ}
        try:
            genai.configure(**kwargs)
        finally:
            os.environ.update(saved)

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def context_window(self) -> int:
        return _context_window(self._model_name)

    @property
    def supports_tool_calls(self) -> bool:
        return True

    @property
    def supports_vision(self) -> bool:
        return True

    def _to_gemini_contents(self, messages: list[Message]) -> tuple[str | None, list]:
        system = None
        contents = []
        for msg in messages:
            if msg.role == "system":
                system = msg.content if isinstance(msg.content, str) else str(msg.content)
                continue
            if msg.role == "tool":
                contents.append({
                    "role": "user",
                    "parts": [{
                        "function_response": {
                            "name": msg.name or "",
                            "response": {"result": msg.content if isinstance(msg.content, str) else json.dumps(msg.content)},
                        }
                    }],
                })
                continue
            if msg.role == "assistant" and msg.tool_calls:
                parts = []
                if msg.content:
                    parts.append({"text": msg.content})
                for tc in msg.tool_calls:
                    fn = tc.get("function", {})
                    try:
                        args = json.loads(fn.get("arguments", "{}"))
                    except (json.JSONDecodeError, TypeError):
                        args = {}
                    parts.append({
                        "function_call": {
                            "name": fn.get("name", ""),
                            "args": args,
                        }
                    })
                contents.append({"role": "model", "parts": parts})
                continue
            role = "model" if msg.role == "assistant" else "user"
            if isinstance(msg.content, str):
                contents.append({"role": role, "parts": [{"text": msg.content}]})
            else:
                parts = []
                for part in msg.content:
                    if part.get("type") == "image":
                        parts.append({
                            "inline_data": {
                                "mime_type": part["media_type"],
                                "data": part["data"],
                            }
                        })
                    else:
                        parts.append({"text": part.get("text", "")})
                contents.append({"role": role, "parts": parts})
        return system, contents

    def _to_gemini_tools(self, tools: list[ToolDefinition]):
        declarations = [
            genai.protos.FunctionDeclaration(
                name=t.name,
                description=t.description,
                parameters=t.parameters,
            )
            for t in tools
        ]
        return [genai.protos.Tool(function_declarations=declarations)]

    def _make_model(self, system: str | None, tools: list[ToolDefinition] | None):
        """Create a GenerativeModel configured with system instruction and tools."""
        self._ensure_configured()
        kwargs = {"model_name": self._model_name}
        if system:
            kwargs["system_instruction"] = system
        if tools:
            kwargs["tools"] = self._to_gemini_tools(tools)
        return genai.GenerativeModel(**kwargs)

    async def complete(
        self,
        messages: list[Message],
        tools: list[ToolDefinition] | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.0,
    ) -> CompletionResult:
        system, contents = self._to_gemini_contents(messages)
        model = self._make_model(system, tools)
        config = genai.GenerationConfig(
            max_output_tokens=max_tokens,
            temperature=temperature,
        )
        response = await model.generate_content_async(contents, generation_config=config)
        if not response.candidates:
            return CompletionResult(
                message=Message(role="assistant", content="", tool_calls=None),
                usage={"prompt_tokens": 0, "completion_tokens": 0},
                model=self._model_name,
                finish_reason="error",
                stop_reason=StopReason.UNKNOWN,
            )
        candidate = response.candidates[0]
        text_parts = []
        tool_calls = []
        for part in candidate.content.parts:
            if hasattr(part, "text") and part.text:
                text_parts.append(part.text)
            elif hasattr(part, "function_call") and part.function_call:
                fc = part.function_call
                tool_calls.append({
                    "id": f"call_{uuid.uuid4().hex[:12]}",
                    "type": "function",
                    "function": {"name": fc.name, "arguments": json.dumps(dict(fc.args))},
                })
        msg = Message(role="assistant", content="".join(text_parts), tool_calls=tool_calls or None)
        usage = response.usage_metadata
        raw_stop = str(candidate.finish_reason)
        normalized = StopReason.TOOL_USE if tool_calls else StopReason.END_TURN
        return CompletionResult(
            message=msg,
            usage={
                "prompt_tokens": usage.prompt_token_count if usage else 0,
                "completion_tokens": usage.candidates_token_count if usage else 0,
            },
            model=self._model_name,
            finish_reason=raw_stop,
            stop_reason=normalized,
        )

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolDefinition] | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.0,
    ) -> AsyncIterator[StreamChunk]:
        system, contents = self._to_gemini_contents(messages)
        model = self._make_model(system, tools)
        config = genai.GenerationConfig(
            max_output_tokens=max_tokens,
            temperature=temperature,
        )
        tool_call_index = 0
        has_tool_calls = False
        last_usage = None
        async for chunk in await model.generate_content_async(
            contents, generation_config=config, stream=True
        ):
            if not chunk.candidates:
                continue
            candidate = chunk.candidates[0]
            for part in candidate.content.parts:
                if hasattr(part, "text") and part.text:
                    yield StreamChunk(delta=part.text)
                elif hasattr(part, "function_call") and part.function_call:
                    fc = part.function_call
                    has_tool_calls = True
                    yield StreamChunk(
                        delta="",
                        tool_call_delta={
                            "index": tool_call_index,
                            "id": f"call_{uuid.uuid4().hex[:12]}",
                            "function": {
                                "name": fc.name,
                                "arguments": json.dumps(dict(fc.args)),
                            },
                        },
                    )
                    tool_call_index += 1
            if hasattr(chunk, "usage_metadata") and chunk.usage_metadata:
                last_usage = chunk.usage_metadata
        usage_dict = None
        if last_usage:
            usage_dict = {
                "prompt_tokens": getattr(last_usage, "prompt_token_count", 0) or 0,
                "completion_tokens": getattr(last_usage, "candidates_token_count", 0) or 0,
            }
        if has_tool_calls:
            yield StreamChunk(finish_reason="tool_calls", stop_reason=StopReason.TOOL_USE, usage=usage_dict)
        else:
            yield StreamChunk(finish_reason="stop", stop_reason=StopReason.END_TURN, usage=usage_dict)

    async def embed(self, text: str) -> list[float]:
        self._ensure_configured()
        result = await genai.embed_content_async(
            model="models/text-embedding-004",
            content=text,
        )
        return result["embedding"]
