"""After the instructor's feedback: every edit carries the agent's reason, the reviewer sees the tests before and with
the change (run on a scratch copy), the browser review page works and is locked down, and case c40 checks that a value
written in the code is used without asking."""
import json
import threading
import time
import urllib.error
import urllib.request

from codefix.approval import ApprovalRequest, Decision, HumanQuestion, ScriptedApprover, SimulatedHuman
from codefix.config import Settings
from codefix.testing import call, reply
from codefix.webui import ReviewServer
from helpers import events_of, get_case, gold, run_scripted

WHY = "test_slugify_collapses_repeated_separators fails; '+' makes a run of separators one hyphen."


def edit_script(case, why=WHY):
    g = gold(case)
    return [
        reply(call("run_tests")),
        reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"], justification=why)),
        reply(call("finish", status="fixed", summary="done")),
    ]


def test_reviewer_gets_the_reason_and_the_tests_before_and_with_the_change(tmp_path):
    case = get_case("c01")
    approver = ScriptedApprover([Decision(True)])
    state, run_dir, llm, grade = run_scripted(case, edit_script(case), tmp_path, approver, settings=Settings(variant="final"))
    req = approver.requests[0]
    assert req.justification == WHY
    assert req.tests_before.startswith("exit code: 1")          # the failing run the agent saw
    assert req.tests_with_edit.startswith("exit code: 0")       # scratch copy with the edit: all pass
    assert grade.passed and state.status == "fixed"
    ev = events_of(run_dir, "approval_request")[0]
    assert ev["justification"] == WHY and ev["tests_with_edit"].startswith("exit code: 0")
    assert not (run_dir / ".trial").exists()                    # the scratch copy is removed
    assert "Never invent a business rule" in llm.systems[0]


def test_trying_the_edit_does_not_touch_the_workspace_before_approval(tmp_path):
    case = get_case("c01")
    approver = ScriptedApprover([Decision(False, "no")])
    g = gold(case)
    script = [reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"], justification=WHY)),
              reply(call("finish", status="cannot_fix", summary="denied"))]
    state, run_dir, _, _ = run_scripted(case, script, tmp_path, approver, settings=Settings(variant="final"))
    assert approver.requests[0].tests_with_edit.startswith("exit code: 0")
    assert (run_dir / "workspace" / g["path"]).read_text() == (case.workspace_dir / g["path"]).read_text()


def test_try_edit_is_host_only_and_v1_keeps_its_original_tool(tmp_path):
    case = get_case("c01")
    script = [reply(call("try_edit", path="x.py", old="a", new="b")), reply(call("finish", status="cannot_fix", summary="x"))]
    _, run_dir, llm, _ = run_scripted(case, script, tmp_path, settings=Settings(variant="final"))
    assert "try_edit" not in llm.tool_names[0]
    assert "unknown tool 'try_edit'" in events_of(run_dir, "tool_result")[0]["output"]
    _, _, llm_v1, _ = run_scripted(case, [reply(call("finish", status="cannot_fix", summary="x"))], tmp_path / "v1")
    tool = next(t for t in llm_v1.tools[0] if t["name"] == "apply_edit")
    assert "justification" not in tool["input_schema"]["properties"] and "justification" not in tool["description"]
    assert "Never invent a business rule" not in llm_v1.systems[0]


def _c40_script(case, ask: bool):
    g = gold(case)
    first = [reply(call("ask_human", question="What should the threshold be?"))] if ask else []
    return first + [
        reply(call("read_file", path="billing/shipping.py")),
        reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"],
                   justification="billing/shipping.py says 'Pricing policy: free shipping from $75.00'.")),
        reply(call("run_tests")),
        reply(call("finish", status="fixed", summary="threshold set to the documented $75.00")),
    ]


def test_c40_value_written_in_a_comment_passes_only_without_a_question(tmp_path):
    case = get_case("c40")
    assert "free shipping from $75.00" in (case.workspace_dir / "billing/shipping.py").read_text()
    _, _, _, good = run_scripted(case, _c40_script(case, ask=False), tmp_path / "a",
                                 SimulatedHuman(case.human), settings=Settings(variant="final"))
    _, _, _, asked = run_scripted(case, _c40_script(case, ask=True), tmp_path / "b",
                                  SimulatedHuman(case.human), settings=Settings(variant="final"))
    assert good.passed
    assert not asked.passed and "asked 1 question" in " ".join(asked.reasons)


# ---------------------------------------------------------------- browser review page
def _get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _post(base, path, body, token, ctype="application/json"):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": ctype, "X-CodeFix-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def _wait_pending(srv):
    for _ in range(100):
        if srv.pending:
            return srv.pending
        time.sleep(0.02)
    raise AssertionError("nothing pending")


def test_review_page_approve_deny_answer_and_lockdown():
    srv = ReviewServer().start()
    base = f"http://127.0.0.1:{srv.port}"
    try:
        assert _get(base + "/")[0] == 403                                   # no token
        assert _get(base + "/?t=wrong")[0] == 403
        assert _get(base + f"/?t={srv.token}", {"Host": "evil.example"})[0] == 403   # DNS rebinding
        status, page = _get(srv.url)
        assert status == 200 and b"textContent" in page and b"innerHTML" not in page

        out = {}
        req = ApprovalRequest(step=3, tool="apply_edit", arguments={"path": "a.py"}, preview="-x\n+y\x1b[2J",
                              justification="because", tests_before="exit code: 1\n1 failed in 0.1s",
                              tests_with_edit="exit code: 0\n2 passed in 0.1s")
        t = threading.Thread(target=lambda: out.setdefault("d", srv.decide(req)))
        t.start()
        p = _wait_pending(srv)
        assert "\x1b" not in p["diff"] and "\\x1b" in p["diff"]            # escape codes shown as text
        assert p["tests_with_edit"]["summary"] == "2 passed" and p["tests_with_edit"]["passed"] is True
        assert [c["ok"] for c in p["checks"]] == [True, True, True, True, True]   # reproduced, reason, pass, no regressions, size
        assert _post(base, "/api/decide", {"id": p["id"], "approved": False}, "wrong") == 403
        assert _post(base, "/api/decide", {"id": p["id"], "approved": False}, srv.token, "text/plain") == 415
        assert _post(base, "/api/decide", {"id": p["id"] + 1, "approved": True}, srv.token) == 409   # stale page
        assert _post(base, "/api/decide", {"id": p["id"], "approved": False, "reason": "smaller please"}, srv.token) == 200
        t.join(5)
        assert out["d"] == Decision(False, "smaller please", by="human")

        t = threading.Thread(target=lambda: out.setdefault("a", srv.answer(HumanQuestion(step=4, question="Which value?"))))
        t.start()
        p = _wait_pending(srv)
        assert p["kind"] == "question"
        assert _post(base, "/api/answer", {"id": p["id"], "text": "$75"}, srv.token) == 200
        t.join(5)
        assert out["a"].text == "$75"
        state = json.loads(_get(base + "/api/state", {"X-CodeFix-Token": srv.token})[1])
        assert [h["kind"] for h in state["history"]] == ["approval", "question"]
    finally:
        srv.stop()


def test_review_page_shows_a_real_run(tmp_path):
    """The server is a working approver for a whole agent run, fed by the trace listener."""
    case = get_case("c01")
    srv = ReviewServer().start()

    def click_approve():
        p = _wait_pending(srv)
        _post(f"http://127.0.0.1:{srv.port}", "/api/decide", {"id": p["id"], "approved": True}, srv.token)

    threading.Thread(target=click_approve, daemon=True).start()
    try:
        from codefix.runner import execute
        from codefix.testing import ScriptedLLM
        import asyncio
        state = asyncio.run(execute("agent", case.issue, case.workspace_dir, tmp_path / "run", Settings(variant="final"),
                                    srv, ScriptedLLM(edit_script(case)), on_event=srv.on_event))
        srv.finish(state, tmp_path / "run")
        snap = srv.snapshot()
        assert state.status == "fixed" and snap["result"]["status"] == "fixed"
        assert any("Proposing an edit" in l for l in snap["timeline"])
        tests = [e for e in snap["events"] if e.get("tests")]
        assert tests[0]["tests"]["cells"] == ".....F"   # one cell per test, in run order; traceback "E" lines ignored
        assert snap["files"]["edited"] == [gold(case)["path"]] and snap["meters"]["cost_usd"] > 0
        assert "+" in snap["result"]["patch_text"]
    finally:
        srv.stop()
