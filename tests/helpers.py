"""Shared helpers for the offline tests (scripted model, real MCP server subprocess)."""
from __future__ import annotations

import asyncio
from pathlib import Path

from codefix.approval import AutoApprover
from codefix.config import Settings
from codefix.grading import Case, Grade, grade_run, load_cases
from codefix.runner import execute
from codefix.state import RunState
from codefix.testing import ScriptedLLM
from codefix.trace import load_trace


def get_case(prefix: str) -> Case:
    return load_cases(ids=[prefix])[0]


def gold(case: Case) -> dict:
    return case.gold_edits[0]


def run_scripted(
    case: Case,
    script: list,
    tmp_path: Path,
    approver=None,
    system: str = "agent",
    settings: Settings | None = None,
    memory_path: Path | None = None,
) -> tuple[RunState, Path, ScriptedLLM, Grade]:
    """Scripted runs default to the first version's behaviour (variant "v1"): these tests check control logic
    with hand-written scripts that do not always reproduce the bug first. Final-version tests pass
    Settings(variant="final") explicitly."""
    llm = ScriptedLLM(script)
    run_dir = tmp_path / f"{case.id}_{system}"
    state = asyncio.run(
        execute(
            system, case.issue, case.workspace_dir, run_dir, settings or Settings(variant="v1"),
            approver or AutoApprover(), llm, faults=case.faults, case_id=case.id, memory_path=memory_path,
        )
    )
    return state, run_dir, llm, grade_run(case, run_dir)


def events_of(run_dir: Path, type_: str) -> list[dict]:
    return [e for e in load_trace(run_dir / "trace.jsonl") if e["type"] == type_]
