"""Test doubles for offline control-logic tests. Not used in real evaluations."""
from __future__ import annotations

import copy
import itertools

from .llm import LLMResponse, ToolCall, Usage

_ids = itertools.count(1)


def call(name: str, **args) -> ToolCall:
    return ToolCall(id=f"toolu_{next(_ids)}", name=name, input=args)


def reply(*calls: ToolCall, text: str = "", input_tokens: int = 1000, output_tokens: int = 200) -> LLMResponse:
    content: list[dict] = []
    if text:
        content.append({"type": "text", "text": text})
    for c in calls:
        content.append({"type": "tool_use", "id": c.id, "name": c.name, "input": c.input})
    return LLMResponse(
        text=text,
        tool_calls=list(calls),
        stop_reason="tool_use" if calls else "end_turn",
        usage=Usage(input_tokens, output_tokens),
        content=content,
    )


class ScriptedLLM:
    """Returns pre-written responses in order. An item may be a callable taking the messages so far."""

    model = "claude-sonnet-5-5"

    def __init__(self, script: list):
        self.script = list(script)
        self.calls = 0
        self.seen: list[list[dict]] = []
        self.tool_names: list[list[str]] = []
        self.systems: list[str] = []
        self.tools: list[list[dict]] = []

    async def complete(self, system: str, messages: list[dict], tools: list[dict]) -> LLMResponse:
        self.calls += 1
        self.seen.append(copy.deepcopy(messages))
        self.tool_names.append([t['name'] for t in tools])
        self.tools.append(copy.deepcopy(tools))
        self.systems.append(system)
        if not self.script:
            raise AssertionError("ScriptedLLM ran out of scripted responses")
        item = self.script.pop(0)
        return item(messages) if callable(item) else item
