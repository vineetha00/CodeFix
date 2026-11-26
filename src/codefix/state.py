"""Explicit run state, saved to state.json after every step."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

TERMINAL_STATUSES = {"fixed", "needs_info", "cannot_fix", "limit_reached", "error"}  # "interrupted" can be resumed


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
    variant: str = "final"
    resumes: int = 0  # how many times this run was resumed after an interruption

    @classmethod
    def load(cls, path: Path) -> "RunState":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        known = cls.__dataclass_fields__
        return cls(**{k: v for k, v in data.items() if k in known})

    def save(self, path: Path | None) -> None:
        if path:
            path = Path(path)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
            os.replace(tmp, path)  # atomic: a crash never leaves a half-written state.json
