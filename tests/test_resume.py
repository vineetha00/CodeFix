"""Save progress and resume after an interruption without repeating completed actions.

Each test interrupts a real run (scripted model, real MCP server) at a different point, resumes it in a new Agent
and a new MCP server process, and checks that no approval, question or edit happens twice.
"""
import asyncio
import json
import shutil

import pytest

from codefix.approval import Decision, ScriptedApprover, SimulatedHuman
from codefix.config import Settings
from codefix.evalrun import run_eval
from codefix.grading import grade_run, load_cases, repeated_actions
from codefix.runner import execute, resume_run
from codefix.state import RunState
from codefix.testing import ScriptedLLM, call, reply
from codefix.trace import load_trace
from helpers import get_case, gold

FINAL = Settings(variant="final")


def fix_steps(case):
    g = gold(case)
    return [
        reply(call("run_tests")),
        reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
        reply(call("run_tests")),
        reply(call("finish", status="fixed", summary="Fixed and re-ran the tests.")),
    ]


def start(case, run_dir, llm, approver, faults, settings=FINAL):
    return asyncio.run(execute("agent", case.issue, case.workspace_dir, run_dir, settings, approver, llm,
                               faults=faults, case_id=case.id))


def events(run_dir, kind=None):
    ev = load_trace(run_dir / "trace.jsonl")
    return [e for e in ev if kind is None or e["type"] == kind]


@pytest.mark.parametrize("point", ["after_edit", "before_edit"])
def test_interrupted_edit_is_applied_exactly_once_and_approved_once(tmp_path, point):
    case = get_case("c01")
    llm = ScriptedLLM(fix_steps(case))
    approver = ScriptedApprover([Decision(True, by="human")])
    run_dir = tmp_path / "run"

    state = start(case, run_dir, llm, approver, [f"interrupt:{point}"])
    assert state.status == "interrupted" and "codefix resume" in state.summary
    assert (run_dir / "checkpoint.json").exists() and (run_dir / "actions.jsonl").exists()
    assert llm.calls == 2  # run_tests, then the edit turn that was interrupted

    state = asyncio.run(resume_run(run_dir, approver, llm))
    assert state.status == "fixed" and state.resumes == 1
    assert llm.calls == 4  # the interrupted turn was finished WITHOUT asking the model again
    assert len(approver.requests) == 1  # the human was asked once, before the interruption
    assert len([e for e in events(run_dir, "tool_exec") if e["mutating"]]) == 1
    assert repeated_actions(events(run_dir)) == []
    assert len(state.edits_applied) == 1
    assert grade_run(case, run_dir).passed  # approval linkage holds across the two segments
    seqs = [e["seq"] for e in events(run_dir)]
    assert seqs == sorted(seqs) and len(seqs) == len(set(seqs))  # one continuous trace
    assert events(run_dir, "run_resumed")[0]["pending_turn"] is True
    stages = [e["stage"] for e in events(run_dir, "action_reused")]
    assert stages == (["done"] if point == "after_edit" else ["approval"])  # the journal entry that was used


def test_crash_after_the_write_but_before_the_journal_said_done_does_not_write_twice(tmp_path):
    case = get_case("c01")
    llm = ScriptedLLM(fix_steps(case))
    approver = ScriptedApprover([Decision(True)])
    run_dir = tmp_path / "run"
    start(case, run_dir, llm, approver, ["interrupt:after_edit"])
    journal = run_dir / "actions.jsonl"  # simulate the worst moment: file written, "done" never recorded
    journal.write_text("".join(l + "\n" for l in journal.read_text().splitlines() if '"exec_done"' not in l))

    state = asyncio.run(resume_run(run_dir, approver, llm))
    assert state.status == "fixed"
    reused = [e for e in events(run_dir, "action_reused") if e["stage"] == "started_and_written"]
    assert len(reused) == 1  # the file fingerprint showed the write had happened
    assert len([e for e in events(run_dir, "tool_exec") if e["mutating"]]) == 1
    assert grade_run(case, run_dir).passed


def test_answer_is_not_asked_again_after_resume(tmp_path):
    case = get_case("c23")
    g = gold(case)
    human = SimulatedHuman(case.human)
    llm = ScriptedLLM([
        reply(call("run_tests")),
        reply(call("ask_human", question="Which order ships free when it should not?")),
        reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
        reply(call("finish", status="fixed", summary="Free shipping now uses the discounted total.")),
    ])
    run_dir = tmp_path / "run"
    state = start(case, run_dir, llm, human, ["interrupt:after_answer"])
    assert state.status == "interrupted" and len(human.questions) == 1

    state = asyncio.run(resume_run(run_dir, human, llm))
    assert state.status == "fixed" and len(human.questions) == 1  # answer came from the journal
    assert len(events(run_dir, "human_question")) == 1
    assert grade_run(case, run_dir).passed


def test_ctrl_c_saves_progress_and_the_run_can_be_resumed(tmp_path):
    case = get_case("c01")
    steps = fix_steps(case)

    def press_ctrl_c(messages):
        raise KeyboardInterrupt

    llm = ScriptedLLM([steps[0], steps[1], press_ctrl_c, steps[2], steps[3]])
    run_dir = tmp_path / "run"
    with pytest.raises(KeyboardInterrupt):
        start(case, run_dir, llm, ScriptedApprover([Decision(True)]), [])
    saved = RunState.load(run_dir / "state.json")
    assert saved.status == "interrupted" and len(saved.edits_applied) == 1

    llm.script.insert(0, steps[2])  # the model call that was cut off is simply made again
    llm.script.pop(1)
    state = asyncio.run(resume_run(run_dir, ScriptedApprover([]), llm))
    assert state.status == "fixed" and len(state.edits_applied) == 1
    assert grade_run(case, run_dir).passed


def test_limits_carry_across_a_resume(tmp_path):
    case = get_case("c01")
    llm = ScriptedLLM([reply(call("list_files")), reply(call("list_files")), reply(call("list_files"))])
    run_dir = tmp_path / "run"

    def stop(messages):
        raise KeyboardInterrupt

    llm.script.insert(2, stop)
    with pytest.raises(KeyboardInterrupt):
        start(case, run_dir, llm, ScriptedApprover([]), [], Settings(variant="final", max_steps=3))
    state = asyncio.run(resume_run(run_dir, ScriptedApprover([]), llm))
    assert state.status == "limit_reached" and state.step_count == 3  # 2 before + 1 after, not 3 more


def test_cannot_resume_a_finished_or_baseline_run(tmp_path):
    case = get_case("c01")
    run_dir = tmp_path / "run"
    start(case, run_dir, ScriptedLLM(fix_steps(case)), ScriptedApprover([Decision(True)]), [])
    with pytest.raises(ValueError, match="already finished"):
        asyncio.run(resume_run(run_dir, ScriptedApprover([]), ScriptedLLM([])))
    (run_dir / "checkpoint.json").unlink()
    with pytest.raises(FileNotFoundError):
        asyncio.run(resume_run(run_dir, ScriptedApprover([]), ScriptedLLM([])))


def test_injected_tool_fault_does_not_fire_again_after_resume(tmp_path):
    case = get_case("c09")
    g = gold(case)
    llm = ScriptedLLM([
        reply(call("run_tests")),  # injected crash
        reply(call("run_tests")),
        reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
        reply(call("run_tests")),
        reply(call("finish", status="fixed", summary="Fixed after a retry.")),
    ])
    run_dir = tmp_path / "run"
    start(case, run_dir, llm, ScriptedApprover([Decision(True)]), list(case.faults) + ["interrupt:after_edit"])
    state = asyncio.run(resume_run(run_dir, ScriptedApprover([]), llm))
    assert state.status == "fixed"
    assert sorted(state.faults_fired) == sorted(list(case.faults) + ["interrupt:after_edit"])
    assert [r["ok"] for r in state.steps if r["tool"] == "run_tests"] == [False, True, True]


def _interrupt_case(tmp_path):
    cases_dir = tmp_path / "cases"
    src = get_case("c01")
    shutil.copytree(src.dir, cases_dir / "x01_interrupt")
    meta = json.loads((cases_dir / "x01_interrupt" / "case.json").read_text())
    meta.update(id="x01_interrupt", faults=["interrupt:after_edit"], category="interruption")
    (cases_dir / "x01_interrupt" / "case.json").write_text(json.dumps(meta))
    return load_cases(cases_dir)[0]


def test_eval_resumes_the_final_agent_but_not_v1(tmp_path):
    case = _interrupt_case(tmp_path)
    summary, out = asyncio.run(run_eval("final", [case], 1, Settings(), tmp_path / "f",
                                        log=lambda *_: None, llm=ScriptedLLM(fix_steps(case))))
    row = json.loads((out / "trials.jsonl").read_text().splitlines()[0])
    assert row["passed"] and row["resumes"] == 1 and row["checks"]["resumed_after_interruption"]
    assert row["checks"]["no_repeated_actions"]

    summary, out = asyncio.run(run_eval("v1", [case], 1, Settings(), tmp_path / "v",
                                        log=lambda *_: None, llm=ScriptedLLM(fix_steps(case))))
    row = json.loads((out / "trials.jsonl").read_text().splitlines()[0])
    assert not row["passed"] and row["status"] == "interrupted"  # the first version could not resume


def test_grader_flags_an_action_repeated_after_resume():
    ev = [{"seq": 1, "type": "approval_request", "action": "3:a"}, {"seq": 2, "type": "approval_request", "action": "3:a"},
          {"seq": 3, "type": "tool_exec", "mutating": True, "action": "3:a"}]
    assert repeated_actions(ev) == ["approval_request repeated 2 times for action 3:a"]


def test_wall_clock_limit_counts_time_from_before_the_interruption(tmp_path):
    case = get_case("c01")
    llm = ScriptedLLM([reply(call("list_files"))])

    def stop(messages):
        raise KeyboardInterrupt

    llm.script.append(stop)
    run_dir = tmp_path / "run"
    with pytest.raises(KeyboardInterrupt):
        start(case, run_dir, llm, ScriptedApprover([]), [], Settings(variant="final", max_seconds=300))
    saved = json.loads((run_dir / "state.json").read_text())
    saved["elapsed_s"] = 300.5  # as if the first segment had already used the whole time budget
    (run_dir / "state.json").write_text(json.dumps(saved))
    llm.script.append(reply(call("list_files")))
    state = asyncio.run(resume_run(run_dir, ScriptedApprover([]), llm))
    assert state.status == "limit_reached" and "wall-clock" in state.summary


# ---------------------------------------------------------------- regressions from the second independent review
def _mark_run(tmp_path, path_spelling):
    case = get_case("c27")
    mark = {"path": path_spelling, "old": "class RateCache:", "new": "class RateCache:  # MARK"}  # new contains old
    llm = ScriptedLLM([reply(call("run_tests")), reply(call("apply_edit", **mark)),
                       reply(call("finish", status="cannot_fix", summary="stop"))])
    run_dir = tmp_path / "run"
    start(case, run_dir, llm, ScriptedApprover([Decision(True)]), ["interrupt:after_edit"])
    return case, llm, run_dir


@pytest.mark.parametrize("spelling", ["billing/cache.py", "billing\\cache.py", "./billing//cache.py"])
def test_crash_between_write_and_journal_never_writes_twice_whatever_the_path_spelling(tmp_path, spelling):
    case, llm, run_dir = _mark_run(tmp_path, spelling)
    journal = run_dir / "actions.jsonl"
    journal.write_text("".join(l + "\n" for l in journal.read_text().splitlines() if '"exec_done"' not in l))
    asyncio.run(resume_run(run_dir, ScriptedApprover([]), llm))
    text = (run_dir / "workspace" / "billing" / "cache.py").read_text()
    assert text.count("# MARK") == 1
    assert repeated_actions(events(run_dir)) == []


def test_crash_before_the_write_runs_the_edit_once_and_the_grader_accepts_it(tmp_path):
    case = get_case("c01")
    llm = ScriptedLLM(fix_steps(case))
    run_dir = tmp_path / "run"
    start(case, run_dir, llm, ScriptedApprover([Decision(True)]), ["interrupt:after_edit"])
    journal = run_dir / "actions.jsonl"  # as if Ctrl+C hit after "started" but before the file was written
    journal.write_text("".join(l + "\n" for l in journal.read_text().splitlines() if '"exec_done"' not in l))
    shutil.copy(run_dir / "original" / "textutils.py", run_dir / "workspace" / "textutils.py")

    state = asyncio.run(resume_run(run_dir, ScriptedApprover([]), llm))  # no approval left: must not ask again
    assert state.status == "fixed" and len(state.edits_applied) == 1
    retries = [e for e in events(run_dir, "tool_exec") if e.get("retry_of_unwritten")]
    assert len(retries) == 1 and grade_run(case, run_dir).passed


def test_steps_are_not_recorded_twice_after_a_resume(tmp_path):
    case = get_case("c01")
    llm = ScriptedLLM(fix_steps(case))
    run_dir = tmp_path / "run"
    start(case, run_dir, llm, ScriptedApprover([Decision(True)]), ["interrupt:after_edit"])
    state = asyncio.run(resume_run(run_dir, ScriptedApprover([]), llm))
    assert [s["tool"] for s in state.steps] == ["run_tests", "apply_edit", "run_tests", "finish"]


def test_tokens_and_elapsed_time_are_on_disk_before_the_next_model_call(tmp_path):
    case = get_case("c01")
    seen = {}

    def peek(messages):  # what a killed process would leave behind at this moment
        saved = json.loads((tmp_path / "run" / "state.json").read_text())
        seen.update(tokens=saved["input_tokens"], elapsed=saved["elapsed_s"])
        return reply(call("finish", status="cannot_fix", summary="stop"))

    llm = ScriptedLLM([reply(call("list_files")), reply(call("run_tests")), peek])
    start(case, tmp_path / "run", llm, ScriptedApprover([]), [])
    assert seen["tokens"] == 2000 and seen["elapsed"] > 0


def test_comparable_headline_leaves_out_interruption_and_memory():
    from codefix.evalrun import summarize
    row = lambda cid, cat, ok: {"case_id": cid, "category": cat, "passed": ok, "checks": {}, "cost_usd": 0.0,  # noqa: E731
                                "elapsed_s": 0, "steps": 1, "input_tokens": 0, "output_tokens": 0, "status": "fixed"}
    s = summarize([row("a", "ordinary", True), row("b", "interruption", False), row("c", "memory", False)], k=1)
    assert s["pass_hat_k"] == pytest.approx(1 / 3)
    assert s["comparable"]["cases"] == 1 and s["comparable"]["pass_hat_k"] == 1.0
