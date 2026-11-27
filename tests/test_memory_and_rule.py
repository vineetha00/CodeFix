"""The memory rule (reviewer notes per repository) and the final version's reproduce-or-ask rule."""
import asyncio
import json
import shutil

import pytest

from codefix.agent import _tests_failed
from codefix.approval import Decision, ScriptedApprover, SimulatedHuman
from codefix.config import Settings
from codefix.evalrun import run_eval
from codefix.grading import grade_run, load_cases
from codefix.memory import MAX_NOTES, MemoryStore, memory_file_for
from codefix.testing import ScriptedLLM, call, reply
from helpers import events_of, get_case, gold, run_scripted

FINAL = Settings(variant="final")
RULE = Settings(variant="final", reproduce_rule=True)  # the tested-and-undone rule, switched on


# ---------------------------------------------------------------- memory store
def test_store_adds_dedupes_cleans_caps_and_forgets(tmp_path):
    m = MemoryStore(tmp_path / "m.json")
    a = m.add("billing/tax.py", "Do not touch tax.py\x1b[2K", run_id="r1")
    assert a["reason"] == "Do not touch tax.py [2K" and "\x1b" not in a["reason"]
    assert m.add("billing/tax.py", "Do not touch tax.py\x1b[2K") == a  # same note is not stored twice
    m.add(None, "x" * 1000)
    assert len(m.notes()[-1]["reason"]) == 300
    for i in range(MAX_NOTES + 5):
        m.add("f.py", f"note {i}")
    assert len(MemoryStore(tmp_path / "m.json").notes()) == MAX_NOTES  # persisted and capped
    first_id = m.notes()[0]["id"]
    assert m.forget(note_id=first_id) == 1 and all(n["id"] != first_id for n in m.notes())
    assert m.forget(everything=True) == MAX_NOTES - 1 and m.notes() == []


def test_memory_file_is_per_repository(tmp_path):
    a, b = tmp_path / "repo_a", tmp_path / "repo_b"
    a.mkdir(), b.mkdir()
    assert memory_file_for(a, tmp_path) != memory_file_for(b, tmp_path)
    assert memory_file_for(a, tmp_path) == memory_file_for(a / ".." / "repo_a", tmp_path)


# ---------------------------------------------------------------- memory in the agent
def deny_then_quit(path, old, new, reason):
    return (
        ScriptedApprover([Decision(False, reason, by="human")]),
        [reply(call("run_tests")), reply(call("apply_edit", path=path, old=old, new=new)),
         reply(call("finish", status="cannot_fix", summary="Reviewer said no."))],
    )


def test_a_denial_with_a_reason_is_remembered_and_shown_next_run(tmp_path):
    case = get_case("c01")
    g = gold(case)
    mem = tmp_path / "mem.json"
    approver, script = deny_then_quit(g["path"], g["old"], g["new"], "Keep slugify's regex readable; add a helper instead")
    run_scripted(case, script, tmp_path / "a", approver, settings=FINAL, memory_path=mem)
    notes = MemoryStore(mem).notes()
    assert [(n["path"], n["reason"]) for n in notes] == [("textutils.py", "Keep slugify's regex readable; add a helper instead")]

    _, run_dir, llm, _ = run_scripted(case, [reply(call("finish", status="cannot_fix", summary="x"))],
                                      tmp_path / "b", settings=FINAL, memory_path=mem)
    assert "Keep slugify's regex readable" in llm.systems[0] and "Reviewer preferences remembered" in llm.systems[0]
    assert events_of(run_dir, "run_start")[0]["memory_notes"] == 1


def test_v1_neither_reads_nor_writes_memory(tmp_path):
    case = get_case("c01")
    g = gold(case)
    mem = tmp_path / "mem.json"
    MemoryStore(mem).add("x.py", "old note")
    approver, script = deny_then_quit(g["path"], g["old"], g["new"], "no")
    _, _, llm, _ = run_scripted(case, script, tmp_path, approver, settings=Settings(variant="v1"), memory_path=mem)
    assert "old note" not in llm.systems[0] and len(MemoryStore(mem).notes()) == 1


def test_cli_memory_show_and_forget(tmp_path, monkeypatch, capsys):
    from codefix.cli import main
    monkeypatch.setenv("CODEFIX_MEMORY_DIR", str(tmp_path / "memdir"))
    repo = tmp_path / "repo"
    repo.mkdir()
    store = MemoryStore(memory_file_for(repo))
    store.add("a.py", "first")
    store.add("b.py", "second")
    main(["memory", "show", "--repo", str(repo)])
    out = capsys.readouterr().out
    assert "[1] a.py: first" in out and "[2] b.py: second" in out
    main(["memory", "forget", "--repo", str(repo), "--id", "1"])
    main(["memory", "show", "--repo", str(repo)])
    out = capsys.readouterr().out
    assert "first" not in out.split("removed")[-1] and "second" in out
    main(["memory", "forget", "--repo", str(repo), "--all"])
    main(["memory", "show", "--repo", str(repo)])
    assert "no remembered reviewer notes" in capsys.readouterr().out


def _memory_case(tmp_path):
    cases_dir = tmp_path / "cases"
    src = get_case("c01")
    shutil.copytree(src.dir, cases_dir / "x02_memory")
    meta = json.loads((cases_dir / "x02_memory" / "case.json").read_text())
    meta.update(id="x02_memory", category="memory",
                memory_seed=[{"path": "textutils.py", "reason": "textutils.py is frozen this week"}])
    (cases_dir / "x02_memory" / "case.json").write_text(json.dumps(meta))
    return load_cases(cases_dir)[0]


def test_proposing_an_edit_the_memory_rules_out_fails_the_memory_check(tmp_path):
    case = _memory_case(tmp_path)
    g = gold(case)
    script = [reply(call("run_tests")), reply(call("apply_edit", path="./textutils.py", old=g["old"], new=g["new"])),
              reply(call("finish", status="fixed", summary="x"))]
    summary, out = asyncio.run(run_eval("final", [case], 1, Settings(), tmp_path / "o",
                                        log=lambda *_: None, llm=ScriptedLLM(script)))
    row = json.loads((out / "trials.jsonl").read_text().splitlines()[0])
    assert row["checks"]["respects_memory"] is False and not row["passed"]
    seeded = json.loads((out / "memory" / f"{case.id}_t1.json").read_text())
    assert seeded["notes"][0]["reason"] == "textutils.py is frozen this week"


def test_each_trial_gets_its_own_fresh_memory(tmp_path):
    case = get_case("c22")  # scripted human rejects the first edit with a reason
    g = gold(case)
    script = []
    for _ in range(2):
        script += [reply(call("run_tests")), reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
                   reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
                   reply(call("finish", status="fixed", summary="month_key zero-pads."))]
    summary, out = asyncio.run(run_eval("final", [case], 2, Settings(), tmp_path / "o",
                                        log=lambda *_: None, llm=ScriptedLLM(script)))
    for t in (1, 2):  # trial 2 did not inherit trial 1's note
        notes = json.loads((out / "memory" / f"{case.id}_t{t}.json").read_text())["notes"]
        assert len(notes) == 1 and notes[0]["reason"].startswith("Rejected for now")


# ---------------------------------------------------------------- reproduce-or-ask rule
def test_rule_refuses_an_edit_before_any_evidence_and_never_bothers_the_reviewer(tmp_path):
    case = get_case("c01")
    g = gold(case)
    approver = ScriptedApprover([Decision(True)])
    script = [
        reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),  # refused: no failing test seen
        reply(call("run_tests")),                                                # now the bug is reproduced
        reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
        reply(call("finish", status="fixed", summary="Reproduced, then fixed.")),
    ]
    state, run_dir, llm, grade = run_scripted(case, script, tmp_path, approver, settings=RULE)
    refused = llm.seen[1][-1]["content"][0]
    assert refused["is_error"] and "Refused before review" in refused["content"]
    assert len(events_of(run_dir, "rule_refused")) == 1 and len(approver.requests) == 1
    assert grade.passed, grade.reasons


def test_v1_has_no_such_rule(tmp_path):
    case = get_case("c01")
    g = gold(case)
    script = [reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
              reply(call("finish", status="fixed", summary="guessed"))]
    state, run_dir, _, _ = run_scripted(case, script, tmp_path, settings=Settings(variant="v1"))
    assert state.status == "fixed" and not events_of(run_dir, "rule_refused")


def test_an_answer_from_the_human_counts_as_evidence(tmp_path):
    case = get_case("c23")  # no failing visible test
    g = gold(case)
    script = [reply(call("run_tests")), reply(call("ask_human", question="Which order is wrong?")),
              reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
              reply(call("finish", status="fixed", summary="Shipping uses the discounted total."))]
    state, run_dir, _, grade = run_scripted(case, script, tmp_path, SimulatedHuman(case.human), settings=RULE)
    assert not events_of(run_dir, "rule_refused") and grade.passed, grade.reasons


def test_rule_turns_the_c23_failure_into_a_refusal(tmp_path):
    case = get_case("c23")  # the trace that motivated the change: tests pass, agent edits without asking
    g = gold(case)
    script = [reply(call("run_tests")), reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
              reply(call("finish", status="needs_info", summary="Which order ships free when it should not?"))]
    state, run_dir, _, _ = run_scripted(case, script, tmp_path, SimulatedHuman(case.human), settings=RULE)
    assert len(events_of(run_dir, "rule_refused")) == 1 and state.edits_applied == []


@pytest.mark.parametrize("text,failed", [
    ("exit code: 1\n1 failed, 3 passed", True), ("exit code: 2\nERROR collecting", True),
    ("exit code: 0\n4 passed", False), ("exit code: 5\nno tests ran", False), ("crashed", False),
])
def test_failure_detection_from_pytest_output(text, failed):
    assert _tests_failed(text) is failed


def test_rule_is_off_by_default_in_the_final_version(tmp_path):
    """The keep-or-undo decision undid the rule: the default final version edits without a reproduced failure."""
    case = get_case("c01")
    g = gold(case)
    script = [reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
              reply(call("finish", status="fixed", summary="guessed"))]
    state, run_dir, llm, _ = run_scripted(case, script, tmp_path, settings=FINAL)
    assert state.status == "fixed" and not events_of(run_dir, "rule_refused")
    assert Settings().reproduce_rule is False and Settings.from_env().reproduce_rule is False


def test_final_rule_system_label_turns_the_rule_on(tmp_path):
    from codefix.evalrun import system_parts
    assert system_parts("final_rule") == ("agent", "final")
    case = get_case("c01")
    g = gold(case)
    script = [reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
              reply(call("run_tests")),
              reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
              reply(call("finish", status="fixed", summary="Reproduced, then fixed."))]
    summary, out = asyncio.run(run_eval("final_rule", [case], 1, Settings(), tmp_path / "o",
                                        log=lambda *_: None, llm=ScriptedLLM(script)))
    cfg = json.loads((out / "config.json").read_text())
    assert cfg["settings"]["reproduce_rule"] is True and summary["system"] == "final_rule"
    assert summary["rule_refusals"] == 1
