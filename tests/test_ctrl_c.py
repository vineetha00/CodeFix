"""One Ctrl+C at the approval prompt must stop the run (asyncio.run used to swallow the first one)."""
import os
import signal
import subprocess
import sys
import textwrap
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"

SCRIPT = textwrap.dedent("""
    import asyncio, os, signal, sys, threading
    sys.path.insert(0, {src!r})
    from codefix.approval import ApprovalRequest, HumanQuestion, InteractiveApprover
    r, w = os.pipe(); os.dup2(r, 0)          # a human who never types anything
    print("ready", flush=True)
    async def main():
        a = InteractiveApprover()
        if {question}:
            a.answer(HumanQuestion(step=1, question="which?"))
        else:
            a.decide(ApprovalRequest(step=1, tool="apply_edit", arguments={{}}, preview="diff"))
    try:
        asyncio.run(main())
        print("RETURNED", flush=True)
    except KeyboardInterrupt:
        print("STOPPED", flush=True)
""")


def _one_ctrl_c(question: bool) -> str:
    proc = subprocess.Popen([sys.executable, "-c", SCRIPT.format(src=str(SRC), question=question)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    assert proc.stdout.readline().strip() == "ready"
    import time
    time.sleep(0.5)                          # let it reach input()
    proc.send_signal(signal.SIGINT)          # exactly one Ctrl+C
    try:
        out, _ = proc.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        return "HUNG"
    return out


def test_one_ctrl_c_stops_at_the_approval_prompt():
    assert "STOPPED" in _one_ctrl_c(question=False)


def test_one_ctrl_c_stops_at_a_question_prompt():
    assert "STOPPED" in _one_ctrl_c(question=True)


def test_ctrl_c_handler_is_restored_after_the_prompt(monkeypatch):
    from codefix.approval import ApprovalRequest, InteractiveApprover
    before = signal.getsignal(signal.SIGINT)
    seen = []
    monkeypatch.setattr("builtins.input", lambda _p: seen.append(signal.getsignal(signal.SIGINT)) or "y")
    assert InteractiveApprover().decide(ApprovalRequest(step=1, tool="apply_edit", arguments={}, preview="d")).approved
    assert seen == [signal.default_int_handler] and signal.getsignal(signal.SIGINT) == before
