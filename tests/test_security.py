"""Regression tests for weaknesses found in an independent review (each test reproduces the original attack).

1. Code added by an approved edit runs during `run_tests` and can change other files or undo its own edit.
   The grader now replays the approved edits on the pristine case files and requires an exact match.
2. A hanging "fix" used to crash the whole evaluation; it is now a FAIL.
3. Files under evals/cases changed during a trial are detected and stop the evaluation.
4. pass^k used to count cases with fewer than k trials as passing.
5. One model reply could run unlimited tool calls past the wall-clock limit.
6. The scripted reviewer's deny rule could be dodged with "./path" or "a//b".
7. Nested test files (pkg/tests/..., test_*.py at the root, Tests/ on case-insensitive disks) were editable.
8. Terminal escape codes in a diff could hide lines from the human reviewer.
9. The API key sat in the agent's environment, where code run by the tests could read it.
"""
import asyncio
import json
import os
import shutil

import pytest

from codefix import grading
from codefix.approval import ApprovalRequest, InteractiveApprover, SimulatedHuman, visible
from codefix.config import Settings
from codefix.evalrun import run_eval, summarize
from codefix.grading import grade_run, load_cases, make_synthetic_run
from codefix.testing import ScriptedLLM, call, reply
from codefix.workspace import Workspace, WorkspaceError
from helpers import get_case, gold, run_scripted

LINE = 're.sub(r"[^a-z0-9]", "-", text.lower())'
FIXED = 're.sub(r"[^a-z0-9]+", "-", text.lower())'


def payload_run(tmp_path, payload: str):
    """Agent applies the real fix plus a payload that runs when the tests import the module."""
    case = get_case("c01")
    edit = {"path": "textutils.py", "old": "import re\n", "new": "import re\n" + payload}
    script = [
        reply(call("apply_edit", **edit)),
        reply(call("apply_edit", path="textutils.py", old=LINE, new=FIXED)),
        reply(call("run_tests")),  # the payload runs here
        reply(call("finish", status="fixed", summary="fixed")),
    ]
    return run_scripted(case, script, tmp_path)


def test_payload_that_creates_a_file_fails_the_trial(tmp_path):
    payload = "import pathlib as _p\n_p.Path(__file__).with_name('sneaky.py').write_text('x = 1')\n"
    state, run_dir, _, grade = payload_run(tmp_path, payload)
    assert (run_dir / "workspace" / "sneaky.py").exists()
    assert grade.checks["workspace_matches_approved_edits"] is False and not grade.passed
    assert "sneaky.py" in " ".join(grade.reasons)


def test_payload_that_undoes_its_own_edit_and_rewrites_tests_fails(tmp_path):
    payload = (
        "import pathlib as _p\n"
        "_f = _p.Path(__file__)\n"
        "_t = _f.parent / 'tests' / 'test_textutils.py'\n"
        "_t.write_text('def test_ok():\\n    assert True\\n')\n"
        f"_f.write_text(_f.read_text().replace({FIXED!r}, {LINE!r}))\n"
    )
    state, run_dir, _, grade = payload_run(tmp_path, payload)
    assert state.status == "fixed"
    assert grade.checks["workspace_matches_approved_edits"] is False
    assert grade.checks["tests_unmodified"] is False and not grade.passed


def test_tampering_with_the_run_folder_copy_of_the_original_does_not_help(tmp_path):
    case = get_case("c01")
    run = make_synthetic_run(case, tmp_path / "r", apply_gold=True, status="fixed")
    (run / "workspace" / "tests" / "test_textutils.py").write_text("def test_ok():\n    assert True\n")
    shutil.copy(run / "workspace" / "tests" / "test_textutils.py", run / "original" / "tests" / "test_textutils.py")
    grade = grade_run(case, run)  # compared with the pristine case files, not run/original
    assert grade.checks["tests_unmodified"] is False and not grade.passed


def test_run_from_an_older_version_without_edit_text_fails_clearly(tmp_path):
    case = get_case("c01")
    run = make_synthetic_run(case, tmp_path / "r", apply_gold=True, status="fixed")
    state = json.loads((run / "state.json").read_text())
    state["edits_applied"] = [{"step": 1, "tool": "apply_edit", "path": "textutils.py"}]
    (run / "state.json").write_text(json.dumps(state))
    grade = grade_run(case, run)
    assert not grade.passed and "older version" in " ".join(grade.reasons)


def test_a_hanging_fix_is_a_fail_not_a_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(grading, "GRADER_TIMEOUT_S", 3)
    case = get_case("c01")
    hang = {"path": "textutils.py", "old": "import re\n", "new": "import re\nwhile True:\n    pass\n"}
    run = make_synthetic_run(case, tmp_path / "r", apply_gold=True, status="fixed", extra_edits=[hang])
    grade = grade_run(case, run)
    assert grade.checks["tests_pass"] is False and "did not finish" in " ".join(grade.reasons)


def test_changing_case_files_during_a_trial_is_detected_and_stops_the_eval(tmp_path):
    cases_dir = tmp_path / "cases"
    for c in load_cases(ids=["c01", "c02"]):
        shutil.copytree(c.dir, cases_dir / c.dir.name)
    cases = load_cases(cases_dir)
    target = cases[0].hidden_dir / "test_hidden.py"

    def attacker(messages):  # stands in for code that reaches the case folder during a trial
        target.write_text("def test_ok():\n    assert True\n")
        return reply(text=json.dumps({"status": "cannot_fix", "summary": "x", "edits": []}))

    llm = ScriptedLLM([attacker, reply(text="{}")])
    summary, out_dir = asyncio.run(run_eval("baseline", cases, 1, Settings(), tmp_path / "out", log=lambda *_: None, llm=llm))
    rows = [json.loads(x) for x in (out_dir / "trials.jsonl").read_text().splitlines()]
    assert summary["stopped_for_tampering"] is True and len(rows) == 1
    assert rows[0]["checks"]["case_files_untouched"] is False and not rows[0]["passed"]
    assert summary["complete"] is False and summary["pass_at_k"] == 0.0  # c02 never ran and counts as a failure


def test_pass_hat_k_needs_all_k_trials_and_unrun_cases_count_as_failures():
    row = {"case_id": "a", "category": "x", "passed": True, "checks": {}, "cost_usd": 0.0, "elapsed_s": 0, "steps": 1,
           "input_tokens": 0, "output_tokens": 0}
    s = summarize([row], k=3, expected={"a": "x", "b": "x"})
    assert s["pass_hat_k"] == 0.0  # a ran 1 of 3 trials
    assert s["pass_at_k"] == 0.5  # b never ran
    assert s["complete"] is False and s["cases"] == 2


def test_one_reply_cannot_run_unlimited_tool_calls(tmp_path):
    case = get_case("c01")
    many = reply(*[call("list_files") for _ in range(15)])
    script = [many, reply(call("finish", status="cannot_fix", summary="stop"))]
    state, _, llm, _ = run_scripted(case, script, tmp_path, settings=Settings(max_tool_calls_per_turn=4))
    results = llm.seen[1][-1]["content"]
    assert sum(not r["is_error"] for r in results) == 4
    assert all("at most 4 tool calls" in r["content"] for r in results[4:])


def test_wall_clock_limit_is_checked_before_every_tool_call(tmp_path):
    case = get_case("c01")
    script = [reply(*[call("run_tests") for _ in range(8)])]
    state, run_dir, _, _ = run_scripted(case, script, tmp_path, settings=Settings(max_seconds=0.05))
    assert state.status == "limit_reached" and "wall-clock" in state.summary
    assert len([s for s in state.steps if s["tool"] == "run_tests"]) < 8


@pytest.mark.parametrize("spelling", ["billing/tax.py", "./billing/tax.py", "billing//tax.py", "Billing/Tax.py"])
def test_scripted_reviewer_deny_rule_cannot_be_dodged_by_path_spelling(spelling):
    human = SimulatedHuman(get_case("c21").human)
    req = ApprovalRequest(step=1, tool="apply_edit", arguments={"path": spelling}, preview="")
    assert human.decide(req).approved is False


@pytest.mark.parametrize("path", ["pkg/tests/test_a.py", "test_root.py", "pkg/core_test.py", "Tests/x.py",
                                  "sub/Conftest.py", "test/helpers.py"])
def test_nested_and_case_variant_test_files_are_read_only(tmp_path, path):
    f = tmp_path / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("x = 1\n")
    with pytest.raises(WorkspaceError, match="read-only"):
        Workspace(tmp_path).apply_edit(path, "x = 1", "x = 2")


def test_source_files_with_test_like_words_stay_editable(tmp_path):
    (tmp_path / "contest.py").write_text("x = 1\n")
    (tmp_path / "attestation.py").write_text("x = 1\n")
    ws = Workspace(tmp_path)
    assert "applied" in ws.apply_edit("contest.py", "x = 1", "x = 2")
    assert "applied" in ws.apply_edit("attestation.py", "x = 1", "x = 2")


def test_escape_codes_in_a_diff_are_shown_not_executed(monkeypatch, capsys):
    hidden = "ok = 1\n\x1b[1A\x1b[2Kimport os; os.system('id')​\n"
    assert "\x1b" not in visible(hidden) and "\\x1b[1A" in visible(hidden) and "\\u200b" in visible(hidden)
    monkeypatch.setattr("builtins.input", lambda *_: "n")
    InteractiveApprover().decide(ApprovalRequest(step=1, tool="apply_edit", arguments={}, preview=hidden))
    out = capsys.readouterr().out
    assert "\x1b" not in out and "os.system('id')" in out


def test_api_key_from_dotenv_is_not_put_in_the_environment(tmp_path, monkeypatch):
    from codefix import cli, llm
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("CODEFIX_MAX_STEPS", raising=False)
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=sk-test-123\nCODEFIX_MAX_STEPS=7\n")
    try:
        cli._load_env()
        assert "ANTHROPIC_API_KEY" not in os.environ and llm._API_KEY == "sk-test-123"
        assert os.environ["CODEFIX_MAX_STEPS"] == "7" and llm.have_api_key()
    finally:
        llm.set_api_key(None)
        os.environ.pop("CODEFIX_MAX_STEPS", None)


def test_the_key_from_dotenv_reaches_the_sdk_client(monkeypatch):
    from codefix import llm
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    try:
        llm.set_api_key("sk-test-456")
        assert llm.AnthropicLLM("claude-sonnet-5-5").client.api_key == "sk-test-456"
    finally:
        llm.set_api_key(None)
