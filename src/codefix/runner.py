"""Runs one agent or baseline trial in a fresh, isolated copy of a repository."""
from __future__ import annotations

import json
import shutil
import time
from datetime import datetime
from pathlib import Path

from .agent import Agent
from .approval import Approver
from .baseline import run_baseline
from .config import Settings, load_pricing
from .fsutil import diff_dirs
from .llm import LLM
from .mcp_client import McpWorkspaceClient
from .state import RunState
from .trace import Trace

_COPY_IGNORE = shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc", ".git")


def new_run_id(prefix: str = "run") -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"  # microseconds: two runs never share a folder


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
) -> RunState:
    """Copy source_dir into run_dir, run the chosen system on the copy, and save state, trace and patch."""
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
    trace = Trace(run_dir / "trace.jsonl")
    state = RunState(run_id=run_dir.name, system=system, issue=issue, model=settings.model, case_id=case_id)
    state_path = run_dir / "state.json"
    started = time.monotonic()

    try:
        if system == "agent":
            async with McpWorkspaceClient(workspace, meta, faults or [], settings.test_timeout_s) as mcp:
                await Agent(llm, mcp, approver, trace, state, settings, pricing, state_path, responder).run(issue)
        else:
            await run_baseline(llm, workspace, issue, approver, trace, state, settings, pricing, state_path)
    except Exception as e:  # keep one broken trial from killing a whole evaluation
        state.status = "error"
        state.summary = f"{type(e).__name__}: {e}"
        state.elapsed_s = round(time.monotonic() - started, 3)
        trace.event("run_error", error=state.summary)

    fired = meta / "faults_fired.json"
    if fired.exists():
        state.faults_fired = json.loads(fired.read_text(encoding="utf-8"))
    (run_dir / "patch.diff").write_text(diff_dirs(original, workspace), encoding="utf-8")
    state.save(state_path)
    return state
