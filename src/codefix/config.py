"""Settings, limits and cost accounting."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = "claude-sonnet-5-5"


@dataclass(frozen=True)
class Settings:
    """Model settings and hard limits for one run. Recorded in every trace."""

    model: str = DEFAULT_MODEL
    max_tokens: int = 4096
    # No sampling parameters (temperature, top_p) are sent: the current SDK and newer Claude models
    # do not accept them, so the model's defaults apply. Recorded here so results state it explicitly.
    sampling: str = "model defaults (no sampling parameters sent)"
    max_steps: int = 20  # model calls per run
    max_cost_usd: float = 0.50  # checked before every model call, so one call may overshoot
    max_seconds: float = 300.0
    max_tool_calls_per_turn: int = 8  # tool calls run from one model reply; the rest get an error
    max_questions: int = 3  # ask_human calls per run (only when a human is available)
    test_timeout_s: int = 30
    # "final" = the final version: resume after interruption and reviewer memory on. "v1" = the first version's
    # behaviour (both off), kept so the first and final versions can be compared on the same cases and graders.
    variant: str = "final"
    # The reproduce-or-ask rule (final variant only). It was tested and UNDONE by the pre-registered keep-or-undo
    # rule (docs/improvement_plan.md), so it is off by default; `final_rule` in evaluation turns it on.
    reproduce_rule: bool = False
    # Where test code runs: "none" (a child process on this machine) or "docker" (a locked-down container;
    # see sandbox.py). Applies to the agent's run_tests tool and to the grader.
    sandbox: str = "none"
    sandbox_image: str = "codefix-sandbox:1"

    @classmethod
    def from_env(cls, **overrides) -> "Settings":
        env = os.environ
        base = cls(
            model=env.get("CODEFIX_MODEL", DEFAULT_MODEL),
            max_steps=int(env.get("CODEFIX_MAX_STEPS", 20)),
            max_cost_usd=float(env.get("CODEFIX_MAX_COST_USD", 0.50)),
            max_seconds=float(env.get("CODEFIX_MAX_SECONDS", 300)),
            variant=env.get("CODEFIX_VARIANT", "final"),
            reproduce_rule=env.get("CODEFIX_REPRODUCE_RULE", "0").strip().lower() in ("1", "true", "yes"),
            sandbox=env.get("CODEFIX_SANDBOX", "none").strip().lower() or "none",
            sandbox_image=env.get("CODEFIX_SANDBOX_IMAGE", "codefix-sandbox:1"),
        )
        if overrides.get("variant") not in (None, "final", "v1"):
            raise ValueError("variant must be 'final' or 'v1'")
        if (overrides.get("sandbox") or base.sandbox) not in ("none", "docker"):
            raise ValueError("sandbox must be 'none' or 'docker' (CODEFIX_SANDBOX)")
        clean = {k: v for k, v in overrides.items() if v is not None}
        return cls(**{**asdict(base), **clean})

    def as_dict(self) -> dict:
        return asdict(self)


def load_pricing(path: Path | None = None) -> dict:
    candidates = [path] if path else []
    if os.environ.get("CODEFIX_PRICING_FILE"):
        candidates.append(Path(os.environ["CODEFIX_PRICING_FILE"]))
    candidates += [Path.cwd() / "pricing.json", REPO_ROOT / "pricing.json"]
    for c in candidates:
        if c and Path(c).is_file():
            return json.loads(Path(c).read_text(encoding="utf-8"))["models"]
    raise FileNotFoundError("pricing.json not found; see README for the expected format")


def cost_usd(model: str, input_tokens: int, output_tokens: int, pricing: dict) -> float:
    """Cost of one model call. Fails loudly for an unpriced model so the cost cap cannot be silently off."""
    if model not in pricing:
        raise KeyError(f"no pricing for model '{model}' in pricing.json")
    p = pricing[model]
    in_rate, out_rate = p["input_per_mtok"], p["output_per_mtok"]
    threshold = p.get("long_prompt_threshold_tokens")
    if threshold and input_tokens > threshold:
        in_rate, out_rate = p["long_input_per_mtok"], p["long_output_per_mtok"]
    return (input_tokens * in_rate + output_tokens * out_rate) / 1_000_000
