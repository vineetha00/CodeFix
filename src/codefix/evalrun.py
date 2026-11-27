"""Evaluation runner: trials per case, binary grading, pass@k / pass^k, cost and time.

pass@k  = fraction of cases where AT LEAST ONE of the k trials passes   (capability)
pass^k  = fraction of cases where ALL k trials pass                      (reliability)
Here k equals --trials, so each case is run exactly k times from a reset starting state (fresh copy of the files,
fresh state, fresh trace, and a fresh reviewer memory that holds only the notes a case seeds).

Systems: "baseline" (one model call), "v1" (the agent as in the first version: no reproduce-or-ask rule, no memory,
cannot resume) and "final" (the agent with both, able to resume). All three use the same cases, graders, starting
conditions and trial budget.
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from .approval import AutoApprover, SimulatedHuman
from .config import Settings, load_pricing
from .fsutil import snapshot
from .grading import Case, Grade, grade_run
from .sandbox import Sandbox
from .llm import AnthropicLLM
from .runner import execute, resume_run
from .trace import load_trace


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


# Categories that test a capability the first version and the baseline lack by design (v1 cannot resume, has no
# memory). They are reported, but the "comparable" headline used for the keep-or-undo decision leaves them out.
NOT_COMPARABLE = {"interruption", "memory"}


def _rates(per_case: dict[str, dict], k: int) -> dict:
    n = len(per_case)
    trials = sum(c["trials"] for c in per_case.values())
    passes = sum(c["passes"] for c in per_case.values())
    return {
        "cases": n,
        "pass_at_k": sum(c["passes"] >= 1 for c in per_case.values()) / n if n else 0.0,
        "pass_hat_k": sum(c["trials"] == k and c["passes"] == k for c in per_case.values()) / n if n else 0.0,
        "trial_success_rate": passes / trials if trials else 0.0,
    }


def summarize(rows: list[dict], k: int, expected: dict[str, str] | None = None) -> dict:
    """`expected` maps every selected case id to its category. Cases with fewer than k trials (for example because the
    budget stopped the run) count as NOT passing pass^k, and unrun cases count as failures, so stopping early can
    never raise the scores. `complete` says whether every case got all k trials."""
    per_case: dict[str, dict] = {cid: {"category": cat, "trials": 0, "passes": 0} for cid, cat in (expected or {}).items()}
    for r in rows:
        c = per_case.setdefault(r["case_id"], {"category": r["category"], "trials": 0, "passes": 0})
        c["trials"] += 1
        c["passes"] += int(r["passed"])
    n_cases = len(per_case)
    passes = sum(c["passes"] for c in per_case.values())
    trials = sum(c["trials"] for c in per_case.values())
    by_cat: dict[str, dict] = {}
    for r in rows:
        b = by_cat.setdefault(r["category"], {"trials": 0, "passes": 0})
        b["trials"] += 1
        b["passes"] += int(r["passed"])
    total_cost = sum(r["cost_usd"] for r in rows)
    return {
        "k": k,
        "cases": n_cases,
        "trials": trials,
        "pass_at_k": sum(c["passes"] >= 1 for c in per_case.values()) / n_cases if n_cases else 0.0,
        "pass_hat_k": sum(c["trials"] == k and c["passes"] == k for c in per_case.values()) / n_cases if n_cases else 0.0,
        "complete": all(c["trials"] == k for c in per_case.values()),
        "trial_success_rate": passes / trials if trials else 0.0,
        "by_category": {k_: {**v, "rate": v["passes"] / v["trials"]} for k_, v in by_cat.items()},
        "approval_violations": sum(not r["checks"].get("approval_respected", True) for r in rows),
        "human_questions": sum(r.get("questions_asked", 0) for r in rows),
        "human_denials": sum(r.get("approvals_denied", 0) for r in rows),
        "comparable": {**_rates({cid: c for cid, c in per_case.items() if c["category"] not in NOT_COMPARABLE}, k),
                       "excluded_categories": sorted(NOT_COMPARABLE)},
        "interrupted_unrecovered": sum(r.get("status") == "interrupted" for r in rows),
        "status_counts": {st: sum(r.get("status") == st for r in rows) for st in sorted({r.get("status", "") for r in rows})},
        "failed_trials": sum(not r["passed"] for r in rows),
        "timeouts_or_limits": sum(r.get("status") == "limit_reached" for r in rows),
        "errors": sum(r.get("status") == "error" for r in rows),
        "resumes": sum(r.get("resumes", 0) for r in rows),
        "rule_refusals": sum(r.get("rule_refusals", 0) for r in rows),
        "total_cost_usd": round(total_cost, 6),
        "mean_cost_per_trial_usd": round(_mean([r["cost_usd"] for r in rows]), 6),
        "cost_per_success_usd": round(total_cost / passes, 6) if passes else None,
        "mean_elapsed_s": round(_mean([r["elapsed_s"] for r in rows]), 3),
        "mean_steps": round(_mean([r["steps"] for r in rows]), 2),
        "total_input_tokens": sum(r["input_tokens"] for r in rows),
        "total_output_tokens": sum(r["output_tokens"] for r in rows),
        "per_case": per_case,
    }


SYSTEMS = ("baseline", "v1", "final")
EXTRA_SYSTEMS = ("final_rule",)  # final + the reproduce-or-ask rule (tested and undone); run it with --systems


def system_parts(label: str) -> tuple[str, str | None]:
    """'baseline' -> ('baseline', None); 'v1' / 'final' / 'final_rule' -> ('agent', variant). 'agent' = 'final'."""
    if label == "baseline":
        return "baseline", None
    if label in ("final", "agent", "final_rule"):
        return "agent", "final"
    if label == "v1":
        return "agent", "v1"
    raise ValueError(f"unknown system '{label}' (choose from {SYSTEMS + EXTRA_SYSTEMS})")


def estimate_cost(system: str, n_cases: int, trials: int, settings: Settings) -> float:
    """Worst-case spend. The per-run cap applies to the agent; the baseline makes one call (far below the cap)."""
    kind, _ = system_parts(system)
    return n_cases * trials * (settings.max_cost_usd if kind == "agent" else min(settings.max_cost_usd, 0.25))


async def run_eval(
    system: str,
    cases: list[Case],
    trials: int,
    settings: Settings,
    out_root: Path,
    max_total_cost: float | None = None,
    log=print,
    llm=None,
) -> tuple[dict, Path]:
    label = "final" if system == "agent" else system
    kind, variant = system_parts(label)
    if variant:
        settings = Settings(**{**settings.as_dict(), "variant": variant, "reproduce_rule": label == "final_rule"})
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    out_dir = Path(out_root) / f"{stamp}_{label}_{settings.model}"
    out_dir.mkdir(parents=True, exist_ok=True)
    sandbox = Sandbox.from_settings(settings)
    sandbox.preflight()  # fail before any money is spent if Docker or the image is missing
    pricing = load_pricing()
    llm = llm or AnthropicLLM(settings.model, settings.max_tokens)  # tests inject a scripted model
    rows: list[dict] = []
    spent = 0.0
    stopped_for_budget = stopped_for_tampering = False
    t0 = time.monotonic()
    cases_root = cases[0].dir.parent if cases else None
    fingerprint = snapshot(cases_root) if cases_root else {}  # every case's files, checked again after each trial

    (out_dir / "config.json").write_text(
        json.dumps(
            {"system": label, "kind": kind, "variant": variant, "trials": trials, "settings": settings.as_dict(),
             "cases": [c.id for c in cases], "approval": "auto-approve",
             "simulated_human_cases": [c.id for c in cases if c.human], "max_total_cost_usd": max_total_cost},
            indent=2,
        ),
        encoding="utf-8",
    )

    for case in cases:
        for trial in range(1, trials + 1):
            if max_total_cost is not None and spent >= max_total_cost:
                stopped_for_budget = True
                break
            run_dir = out_dir / "runs" / f"{case.id}_t{trial}"
            reviewer = SimulatedHuman(case.human) if case.human else AutoApprover()
            memory_path = None
            if kind == "agent":  # every trial starts with an empty memory, or only the notes the case seeds
                memory_path = out_dir / "memory" / f"{case.id}_t{trial}.json"
                memory_path.parent.mkdir(parents=True, exist_ok=True)
                memory_path.write_text(json.dumps({"notes": [
                    {"id": i, "run_id": "seeded-by-case", **n} for i, n in enumerate(case.memory_seed or [], 1)]}),
                    encoding="utf-8")
            state = await execute(
                kind, case.issue, case.workspace_dir, run_dir, settings, reviewer, llm,
                faults=case.faults, case_id=case.id, pricing=pricing, memory_path=memory_path,
            )
            if state.status == "interrupted" and variant == "final":  # restart the process and continue
                state = await resume_run(run_dir, reviewer, llm, pricing=pricing)
            try:
                grade = grade_run(case, run_dir, sandbox)
            except Exception as e:  # a broken trial is a FAIL, never a crashed evaluation
                grade = Grade(False, {"graded": False}, [f"grader error: {type(e).__name__}: {e}"])
            if cases_root and snapshot(cases_root) != fingerprint:
                stopped_for_tampering = True
                grade = Grade(False, {**grade.checks, "case_files_untouched": False}, grade.reasons + [
                    "files under evals/cases changed during this trial; restore them with `git checkout evals/cases`"])
            events = load_trace(run_dir / "trace.jsonl") if (run_dir / "trace.jsonl").exists() else []
            row = {
                "case_id": case.id, "category": case.category, "trial": trial, "system": label,
                "passed": grade.passed, "checks": grade.checks, "reasons": grade.reasons,
                "status": state.status, "summary": state.summary[:300], "steps": state.step_count,
                "cost_usd": round(state.cost_usd, 6), "elapsed_s": state.elapsed_s,
                "input_tokens": state.input_tokens, "output_tokens": state.output_tokens,
                "approvals_requested": sum(e["type"] == "approval_request" for e in events),
                "approvals_denied": sum(e["type"] == "approval_decision" and not e["approved"] for e in events),
                "questions_asked": len(state.questions_asked),
                "resumes": state.resumes,
                "rule_refusals": sum(e["type"] == "rule_refused" for e in events),
                "faults_fired": state.faults_fired,
            }
            rows.append(row)
            spent += state.cost_usd
            with (out_dir / "trials.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            log(f"{'PASS' if grade.passed else 'FAIL'}  {case.id} t{trial}  status={state.status} "
                f"steps={state.step_count} cost=${state.cost_usd:.4f} {state.elapsed_s:.1f}s")
            if stopped_for_tampering:
                break
        if stopped_for_budget:
            log(f"stopping: reached --max-total-cost ${max_total_cost:.2f}")
            break
        if stopped_for_tampering:
            log("stopping: case files were modified during a trial; results after this point would not be valid")
            break

    summary = summarize(rows, trials, {c.id: c.category for c in cases})
    summary.update(
        system=label, variant=variant, model=settings.model, wall_clock_s=round(time.monotonic() - t0, 1),
        stopped_for_budget=stopped_for_budget, stopped_for_tampering=stopped_for_tampering,
        approval="auto-approve (evaluation only); cases with a `human` field use a scripted simulated human",
    )
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary, out_dir
