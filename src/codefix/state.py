"""Explicit run state, saved to state.json after every step."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

TERMINAL_STATUSES = {"fixed", "needs_info", "cannot_fix", "limit_reached", "error"}


@dataclass
class RunState:
    run_id: str
    system: str  # "agent" or "baseline"
    issue: str
    model: str
    case_id: str | None = None
    status: str = "running"
    summary: str = ""
    step_count: int = 0  # model calls so far
    steps: list[dict] = field(default_factory=list)  # one record per tool call
    edits_applied: list[dict] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    elapsed_s: float = 0.0
    faults_fired: list[str] = field(default_factory=list)
    questions_asked: list[dict] = field(default_factory=list)  # ask_human calls: step, question, answer

    def save(self, path: Path | None) -> None:
        if path:
            Path(path).write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
