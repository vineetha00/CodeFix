"""Model interface. AnthropicLLM calls the Claude API; tests use ScriptedLLM (codefix.testing)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


class LLMError(RuntimeError):
    """The model call failed (network, auth, rate limit, API error)."""


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall]
    stop_reason: str
    usage: Usage
    content: list[dict] = field(default_factory=list)  # assistant blocks to append to the conversation


class LLM(Protocol):
    model: str

    async def complete(self, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse: ...


_API_KEY: str | None = None


def set_api_key(key: str | None) -> None:
    """Hand the key to the SDK directly, so it never sits in this process's environment where code run by the
    tests could read it (for example through /proc on Linux)."""
    global _API_KEY
    _API_KEY = key


def have_api_key() -> bool:
    import os
    return bool(_API_KEY or os.environ.get("ANTHROPIC_API_KEY"))


class AnthropicLLM:
    def __init__(self, model: str, max_tokens: int = 4096, client=None):
        import anthropic

        self.model = model
        self.max_tokens = max_tokens
        self._anthropic = anthropic
        self.client = client or (anthropic.AsyncAnthropic(api_key=_API_KEY) if _API_KEY else anthropic.AsyncAnthropic())

    async def complete(self, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse:
        kwargs: dict = {"model": self.model, "max_tokens": self.max_tokens, "system": system, "messages": messages}
        if tools:
            kwargs["tools"] = tools
        try:
            resp = await self.client.messages.create(**kwargs)
        except self._anthropic.APIError as e:
            raise LLMError(f"{type(e).__name__}: {e}") from e

        content: list[dict] = []
        texts: list[str] = []
        calls: list[ToolCall] = []
        for block in resp.content:
            if block.type == "text":
                content.append({"type": "text", "text": block.text})
                texts.append(block.text)
            elif block.type == "tool_use":
                content.append({"type": "tool_use", "id": block.id, "name": block.name, "input": block.input})
                calls.append(ToolCall(block.id, block.name, dict(block.input)))
        return LLMResponse(
            text="\n".join(texts),
            tool_calls=calls,
            stop_reason=str(resp.stop_reason),
            usage=Usage(resp.usage.input_tokens, resp.usage.output_tokens),
            content=content,
        )
