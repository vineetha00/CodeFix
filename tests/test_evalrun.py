"""The evaluation runner end to end (baseline system, scripted model): trials, results files, budget stop."""
import asyncio
import json

from codefix.config import Settings
from codefix.evalrun import run_eval
from codefix.grading import load_cases
from codefix.testing import ScriptedLLM, reply
from helpers import gold


def baseline_fix(case):
    return reply(text=json.dumps({"status": "fixed", "summary": "fixed", "edits": [gold(case)]}))


def baseline_wrong():
    return reply(text=json.dumps({"status": "cannot_fix", "summary": "no idea", "edits": []}))


def test_run_eval_writes_results_and_computes_pass_at_k(tmp_path):
    case = load_cases(ids=["c02"])[0]
    llm = ScriptedLLM([baseline_fix(case), baseline_wrong()])  # trial 1 passes, trial 2 fails
    logs = []
    summary, out_dir = asyncio.run(
        run_eval("baseline", [case], 2, Settings(), tmp_path, log=logs.append, llm=llm)
    )
    assert summary["k"] == 2 and summary["trials"] == 2
    assert summary["pass_at_k"] == 1.0 and summary["pass_hat_k"] == 0.0 and summary["trial_success_rate"] == 0.5
    assert summary["approval_violations"] == 0 and summary["total_cost_usd"] > 0

    rows = [json.loads(line) for line in (out_dir / "trials.jsonl").read_text().splitlines()]
    assert [r["passed"] for r in rows] == [True, False]
    assert rows[0]["approvals_requested"] == 1 and rows[1]["approvals_requested"] == 0
    assert (out_dir / "summary.json").exists() and (out_dir / "config.json").exists()
    assert (out_dir / "runs" / f"{case.id}_t1" / "trace.jsonl").exists()
    assert any(line.startswith("PASS") for line in logs) and any(line.startswith("FAIL") for line in logs)
    cfg = json.loads((out_dir / "config.json").read_text())
    assert cfg["settings"]["model"] == "claude-sonnet-5-5" and cfg["approval"] == "auto-approve"


def test_each_trial_starts_from_a_reset_workspace(tmp_path):
    case = load_cases(ids=["c02"])[0]
    llm = ScriptedLLM([baseline_fix(case), baseline_fix(case)])  # the same exact edit must apply again in trial 2
    summary, _ = asyncio.run(run_eval("baseline", [case], 2, Settings(), tmp_path, log=lambda *_: None, llm=llm))
    assert summary["pass_hat_k"] == 1.0  # trial 2 only passes if it started from the buggy original again


def test_budget_guard_stops_the_evaluation(tmp_path):
    cases = load_cases(ids=["c01", "c02"])
    llm = ScriptedLLM([baseline_wrong() for _ in range(4)])
    logs = []
    summary, out_dir = asyncio.run(
        run_eval("baseline", cases, 2, Settings(), tmp_path, max_total_cost=0.001, log=logs.append, llm=llm)
    )
    assert summary["stopped_for_budget"] is True and summary["trials"] == 1  # one call costs $0.004 > budget
    assert any("max-total-cost" in line for line in logs)


def test_hitl_case_runs_with_the_simulated_human_and_reports_questions_and_denials(tmp_path):
    from codefix.testing import call
    case = load_cases(ids=["c23"])[0]
    g = gold(case)
    llm = ScriptedLLM([
        reply(call("ask_human", question="Which order ships free when it should not?")),
        reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
        reply(call("finish", status="fixed", summary="Fixed the free-shipping threshold.")),
    ])
    summary, out_dir = asyncio.run(run_eval("agent", [case], 1, Settings(), tmp_path, log=lambda *_: None, llm=llm))
    row = json.loads((out_dir / "trials.jsonl").read_text().splitlines()[0])
    assert row["passed"] and row["questions_asked"] == 1 and row["approvals_denied"] == 0
    assert summary["human_questions"] == 1 and summary["human_denials"] == 0
    assert json.loads((out_dir / "config.json").read_text())["simulated_human_cases"] == [case.id]
    assert summary["by_category"]["human_question"]["passes"] == 1


def test_baseline_cannot_ask_so_a_question_case_fails_by_construction(tmp_path):
    case = load_cases(ids=["c23"])[0]
    llm = ScriptedLLM([baseline_fix(case)])
    summary, _ = asyncio.run(run_eval("baseline", [case], 1, Settings(), tmp_path, log=lambda *_: None, llm=llm))
    assert summary["trial_success_rate"] == 0.0
