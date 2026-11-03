"""Shared bookkeeping for one model call: tokens, cost, latency, trace event."""
from __future__ import annotations

from .config import Settings, cost_usd
from .llm import LLMResponse
from .state import RunState
from .trace import Trace, clip


def account_call(
    state: RunState,
    trace: Trace,
    settings: Settings,
    pricing: dict,
    resp: LLMResponse,
    step: int,
    latency_s: float,
) -> float:
    cost = cost_usd(settings.model, resp.usage.input_tokens, resp.usage.output_tokens, pricing)
    state.input_tokens += resp.usage.input_tokens
    state.output_tokens += resp.usage.output_tokens
    state.cost_usd += cost
    trace.event(
        "model_call",
        step=step,
        model=settings.model,
        input_tokens=resp.usage.input_tokens,
        output_tokens=resp.usage.output_tokens,
        cost_usd=round(cost, 6),
        latency_s=round(latency_s, 3),
        stop_reason=resp.stop_reason,
        text=clip(resp.text),
        tool_calls=[{"name": c.name, "input": clip(str(c.input), 1000)} for c in resp.tool_calls],
    )
    return cost
