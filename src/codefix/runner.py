"""Runs one agent or baseline trial in a fresh, isolated copy of a repository, and resumes interrupted agent runs."""
from __future__ import annotations

import asyncio
import json
import shutil
import time
from datetime import datetime
from pathlib import Path

from .agent import Agent
from .approval import Approver
from .baseline import run_baseline
from .checkpoint import Journal, load_checkpoint, split_faults
from .config import Settings, load_pricing
from .fsutil import diff_dirs
from .llm import LLM
from .mcp_client import McpWorkspaceClient
from .memory import MemoryStore
from .sandbox import Sandbox
from .state import TERMINAL_STATUSES, RunState
from .trace import Trace

_COPY_IGNORE = shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc", ".git")


def new_run_id(prefix: str = "run") -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"  # microseconds: two runs never share a folder


def _finish_files(run_dir: Path, state: RunState) -> None:
    fired = run_dir / "meta" / "faults_fired.json"
    if fired.exists():
        for f in json.loads(fired.read_text(encoding="utf-8")):
            if f not in state.faults_fired:
                state.faults_fired.append(f)
    (run_dir / "patch.diff").write_text(diff_dirs(run_dir / "original", run_dir / "workspace"), encoding="utf-8")
    state.save(run_dir / "state.json")


async def execute(
    system: str,
    issue: str,
    source_dir: Path,
    run_dir: Path,
    settings: Settings,
    approver: Approver,
    llm: LLM,
    faults: list[str] | None = None,
    case_id: str | None = None,
    pricing: dict | None = None,
    responder=None,
    memory_path: Path | None = None,
    on_event=None,
) -> RunState:
    """Copy source_dir into run_dir, run the chosen system on the copy, and save state, trace and patch.

    memory_path: the reviewer-memory file to read and update (final variant only); None turns memory off.
    An agent run that is interrupted ends with status "interrupted" and can be continued with resume_run().
    """
    if system not in ("agent", "baseline"):
        raise ValueError("system must be 'agent' or 'baseline'")
    run_dir = Path(run_dir)
    if run_dir.exists():
        shutil.rmtree(run_dir)  # every trial starts from a clean slate
    original, workspace, meta = run_dir / "original", run_dir / "workspace", run_dir / "meta"
    shutil.copytree(source_dir, original, ignore=_COPY_IGNORE)
    shutil.copytree(source_dir, workspace, ignore=_COPY_IGNORE)
    meta.mkdir(parents=True)

    pricing = pricing or load_pricing()
    if responder is None and hasattr(approver, "answer"):
        responder = approver  # a reviewer who can approve diffs can also answer questions
    trace = Trace(run_dir / "trace.jsonl", listener=on_event)
    state = RunState(run_id=run_dir.name, system=system, issue=issue, model=settings.model, case_id=case_id,
                     variant=settings.variant if system == "agent" else "baseline")
    state_path = run_dir / "state.json"
    started = time.monotonic()
    tool_faults, interrupt_specs = split_faults(faults)

    try:
        if system == "agent":
            run_info = {"system": system, "issue": issue, "case_id": case_id, "faults": faults or [],
                        "settings": settings.as_dict(),
                        "memory_path": str(memory_path) if memory_path else None}
            memory = MemoryStore(memory_path) if memory_path else None
            async with McpWorkspaceClient(workspace, meta, tool_faults, settings.test_timeout_s,
                                          Sandbox.from_settings(settings)) as mcp:
                await Agent(
                    llm, mcp, approver, trace, state, settings, pricing, state_path, responder,
                    checkpoint_path=run_dir / "checkpoint.json", journal=Journal(run_dir / "actions.jsonl"),
                    interrupt_specs=interrupt_specs, memory=memory, run_info=run_info,
                ).run(issue)
        else:
            await run_baseline(llm, workspace, issue, approver, trace, state, settings, pricing, state_path)
    except (KeyboardInterrupt, SystemExit, asyncio.CancelledError):
        _finish_files(run_dir, state)
        raise
    except Exception as e:  # keep one broken trial from killing a whole evaluation
        state.status = "error"
        state.summary = f"{type(e).__name__}: {e}"
        state.elapsed_s = round(time.monotonic() - started, 3)
        trace.event("run_error", error=state.summary)

    _finish_files(run_dir, state)
    return state


async def resume_run(
    run_dir: Path,
    approver: Approver,
    llm: LLM,
    pricing: dict | None = None,
    responder=None,
    on_event=None,
) -> RunState:
    """Continue an interrupted agent run in place: same workspace, same trace (continued), same limits.

    Actions recorded in the run's journal (approvals, answers, applied edits) are reused, never repeated.
    """
    run_dir = Path(run_dir)
    cp_path, state_path = run_dir / "checkpoint.json", run_dir / "state.json"
    if not cp_path.exists() or not state_path.exists():
        raise FileNotFoundError(f"{run_dir} has no checkpoint; only agent runs can be resumed")
    checkpoint = load_checkpoint(cp_path)
    state = RunState.load(state_path)
    if state.status in TERMINAL_STATUSES:
        raise ValueError(f"run already finished with status '{state.status}'; nothing to resume")

    settings = Settings(**checkpoint["settings"])
    pricing = pricing or load_pricing()
    if responder is None and hasattr(approver, "answer"):
        responder = approver
    tool_faults, interrupt_specs = split_faults(checkpoint.get("faults"))
    memory_path = checkpoint.get("memory_path")
    memory = MemoryStore(Path(memory_path)) if memory_path else None
    trace = Trace(run_dir / "trace.jsonl", append=True, listener=on_event)

    try:
        async with McpWorkspaceClient(run_dir / "workspace", run_dir / "meta", tool_faults, settings.test_timeout_s,
                                      Sandbox.from_settings(settings)) as mcp:
            await Agent(
                llm, mcp, approver, trace, state, settings, pricing, state_path, responder,
                checkpoint_path=cp_path, journal=Journal(run_dir / "actions.jsonl"),
                interrupt_specs=interrupt_specs, memory=memory,
                run_info={k: checkpoint.get(k) for k in ("system", "issue", "case_id", "faults", "settings", "memory_path")},
            ).run(checkpoint["issue"], checkpoint=checkpoint)
    except (KeyboardInterrupt, SystemExit, asyncio.CancelledError):
        _finish_files(run_dir, state)
        raise
    except Exception as e:
        state.status = "error"
        state.summary = f"{type(e).__name__}: {e}"
        trace.event("run_error", error=state.summary)

    _finish_files(run_dir, state)
    return state
