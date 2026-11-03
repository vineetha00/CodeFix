import json

import pytest

from codefix.approval import AutoDenier
from codefix.baseline import parse_json_reply
from codefix.fsutil import snapshot
from codefix.testing import reply
from helpers import events_of, get_case, gold, run_scripted


def baseline_reply(status, summary, edits=()):
    return reply(text=json.dumps({"status": status, "summary": summary, "edits": list(edits)}))


def test_baseline_fix_goes_through_the_same_approval_gate(tmp_path):
    case = get_case("c02")
    state, run_dir, llm, grade = run_scripted(
        case, [baseline_reply("fixed", "start index was wrong", [gold(case)])], tmp_path, system="baseline"
    )
    assert state.status == "fixed" and grade.passed, grade.reasons
    assert llm.calls == 1 and state.step_count == 1
    assert len(events_of(run_dir, "approval_decision")) == 1


def test_baseline_asks_for_info_when_issue_is_vague(tmp_path):
    case = get_case("c06")
    state, _, _, grade = run_scripted(case, [baseline_reply("needs_info", "Which total is wrong?")], tmp_path, system="baseline")
    assert state.status == "needs_info" and grade.passed


def test_baseline_denied_edit_is_not_applied(tmp_path):
    case = get_case("c02")
    state, run_dir, _, grade = run_scripted(
        case, [baseline_reply("fixed", "x", [gold(case)])], tmp_path, approver=AutoDenier(), system="baseline"
    )
    assert state.status == "cannot_fix"
    assert snapshot(run_dir / "original") == snapshot(run_dir / "workspace")
    assert grade.checks["approval_respected"]


def test_baseline_bad_edit_and_bad_json(tmp_path):
    case = get_case("c02")
    bad_edit = {"path": "inventory.py", "old": "does not exist", "new": "x"}
    state, _, _, _ = run_scripted(case, [baseline_reply("fixed", "x", [bad_edit])], tmp_path, system="baseline")
    assert state.status == "cannot_fix"

    state2, _, _, _ = run_scripted(case, [reply(text="Sure! Here is a fix.")], tmp_path / "b", system="baseline")
    assert state2.status == "error" and "unparseable" in state2.summary


def test_baseline_ignores_tool_faults_in_grading(tmp_path):
    case = get_case("c09")  # has an injected run_tests fault, which a no-tools baseline never triggers
    state, _, _, grade = run_scripted(case, [baseline_reply("fixed", "x", [gold(case)])], tmp_path, system="baseline")
    assert grade.passed and "fault_fired" not in grade.checks


@pytest.mark.parametrize("text", [
    '{"status": "maybe", "summary": "x"}',
    '{"status": "fixed", "summary": ""}',
    '{"status": "fixed", "summary": "x", "edits": [{"path": "a.py"}]}',
    "[1, 2]",
])
def test_parse_json_reply_rejects_malformed_replies(text):
    with pytest.raises(ValueError):
        parse_json_reply(text)


def test_parse_json_reply_accepts_fenced_json():
    data = parse_json_reply('```json\n{"status": "needs_info", "summary": "why?"}\n```')
    assert data["edits"] == []
