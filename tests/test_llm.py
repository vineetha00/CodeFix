"""AnthropicLLM against the REAL anthropic SDK, with HTTP faked at the transport layer (no network, no key)."""
import asyncio
import json

import pytest

try:  # anthropic 1.x ships its own HTTP client package
    import httpx2 as httpx
except ImportError:  # older SDKs
    import httpx

from codefix.llm import AnthropicLLM, LLMError

MESSAGE = {
    "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
    "content": [
        {"type": "text", "text": "Let me look."},
        {"type": "tool_use", "id": "toolu_1", "name": "read_file", "input": {"path": "a.py"}},
    ],
    "stop_reason": "tool_use", "stop_sequence": None,
    "usage": {"input_tokens": 123, "output_tokens": 45},
}


def make_llm(handler, **kwargs):
    import anthropic

    client = anthropic.AsyncAnthropic(
        api_key="test-key", http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    return AnthropicLLM("claude-sonnet-5-5", client=client, **kwargs)


def test_request_shape_and_response_parsing():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=MESSAGE)

    llm = make_llm(handler, max_tokens=777)
    tools = [{"name": "read_file", "description": "d", "input_schema": {"type": "object", "properties": {}}}]
    resp = asyncio.run(llm.complete("system prompt", [{"role": "user", "content": "hi"}], tools))

    body = seen["body"]
    assert body["model"] == "claude-sonnet-5-5" and body["max_tokens"] == 777
    assert body["system"] == "system prompt" and body["tools"] == tools
    assert "temperature" not in body and "top_p" not in body  # model defaults; the SDK/newer models reject them

    assert resp.text == "Let me look."
    assert [(c.id, c.name, c.input) for c in resp.tool_calls] == [("toolu_1", "read_file", {"path": "a.py"})]
    assert (resp.usage.input_tokens, resp.usage.output_tokens) == (123, 45)
    assert resp.content[1] == {"type": "tool_use", "id": "toolu_1", "name": "read_file", "input": {"path": "a.py"}}


def test_tools_are_omitted_when_empty():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=MESSAGE)

    asyncio.run(make_llm(handler).complete("s", [{"role": "user", "content": "x"}], []))
    assert "tools" not in seen["body"]


def test_api_errors_become_llm_errors():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"type": "error", "error": {"type": "authentication_error", "message": "bad key"}})

    with pytest.raises(LLMError, match="bad key"):
        asyncio.run(make_llm(handler).complete("s", [{"role": "user", "content": "x"}], []))
