"""Live progress display: plain-English lines from trace events, colour only on a terminal, never breaks a run."""
import io
import json
from types import SimpleNamespace

from codefix.approval import color_diff
from codefix.progress import ProgressPrinter, summarize_tests
from codefix.trace import Trace

FAILING = ("exit code: 1\n..F.\n=== FAILURES ===\n____ test_months_in_order ____\nE assert 1 == 2\n"
           "=== short test summary info ===\nFAILED tests/test_report.py::test_months_in_order\n1 failed, 3 passed in 0.02s\n")


def lines(events, **kw):
    out = io.StringIO()
    p = ProgressPrinter(stream=out, color=kw.get("color", False))
    for e in events:
        p(e)
    return out.getvalue().splitlines()


def test_test_summary_names_the_failing_test():
    assert summarize_tests(FAILING) == ("1 failed, 3 passed (test_months_in_order)", False)
    assert summarize_tests("exit code: 0\n....\n4 passed in 0.01s\n") == ("4 passed", True)


def test_one_line_per_step_in_plain_english():
    out = lines([
        {"type": "run_start", "model": "m", "issue": "Months are out of order", "settings": {"sandbox": "docker"}},
        {"type": "tool_call", "step": 1, "tool": "run_tests", "args": "{}", "action": "1:run_tests"},
        {"type": "tool_result", "step": 1, "tool": "run_tests", "ok": True, "output": FAILING},
        {"type": "tool_call", "step": 2, "tool": "read_file", "args": json.dumps({"path": "billing/report.py"})},
        {"type": "tool_call", "step": 3, "tool": "apply_edit", "args": json.dumps({"path": "billing/report.py"})},
        {"type": "approval_request", "step": 3, "tool": "apply_edit", "path": "billing/report.py"},
        {"type": "approval_decision", "approved": False, "reason": "smaller change please", "by": "human"},
        {"type": "tool_result", "step": 3, "tool": "apply_edit", "ok": False, "output": "The human reviewer DENIED this"},
        {"type": "approval_decision", "approved": True, "by": "human"},
        {"type": "tool_result", "step": 4, "tool": "apply_edit", "ok": True, "output": "edited"},
    ])
    text = "\n".join(out)
    assert "Docker sandbox" in out[0]
    assert "[step 1] Running the tests" in text
    assert "✗ 1 failed, 3 passed (test_months_in_order)" in text
    assert "[step 2] Reading billing/report.py" in text
    assert "[step 3] Proposing an edit to billing/report.py" in text
    assert "needs approval" in text
    assert "✗ denied: smaller change please" in text
    assert "DENIED" not in text          # the denial is shown once, not twice
    assert "✓ approved by you" in text and "✓ edit applied" in text


def test_colour_only_when_asked_and_escape_codes_from_the_repo_are_made_visible():
    evil = {"type": "tool_call", "step": 1, "tool": "read_file", "args": json.dumps({"path": "a\x1b[2Jb.py"})}
    plain = lines([evil])[0]
    assert "\x1b" not in plain and "\\x1b" in plain
    coloured = lines([{"type": "approval_decision", "approved": True, "by": "human"}], color=True)[0]
    assert "\033[32m" in coloured


def test_display_errors_never_reach_the_run(tmp_path):
    def broken(_event):
        raise RuntimeError("display failed")
    t = Trace(tmp_path / "trace.jsonl", listener=broken)
    assert t.event("run_start") == 1  # still recorded
    assert len((tmp_path / "trace.jsonl").read_text().splitlines()) == 1
    assert lines([{"type": "tool_call", "args": None, "tool": None}]) is not None  # odd events are skipped quietly


def test_listener_sees_every_event_in_order(tmp_path):
    seen = []
    t = Trace(tmp_path / "trace.jsonl", listener=seen.append)
    t.event("a", x=1)
    t.event("b")
    assert [e["type"] for e in seen] == ["a", "b"] and seen[0]["x"] == 1


def test_summary_shows_status_cost_time_and_where_the_trace_is():
    out = io.StringIO()
    state = SimpleNamespace(status="fixed", summary="zero-padded the month", step_count=4, cost_usd=0.0312,
                            elapsed_s=11.2, input_tokens=12000, output_tokens=800)
    ProgressPrinter(stream=out, color=False).summary(state, "runs/agent_x")
    text = out.getvalue()
    assert "■ Fixed" in text and "4 steps" in text and "$0.0312" in text and "11.2s" in text
    assert "runs/agent_x/trace.jsonl" in text and "runs/agent_x/patch.diff" in text


def test_diff_colouring_keeps_the_text():
    diff = "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-old\n+new\n same"
    coloured = color_diff(diff)
    assert "\033[31m-old" in coloured and "\033[32m+new" in coloured
    import re
    assert re.sub(r"\033\[[0-9;]*m", "", coloured) == diff
