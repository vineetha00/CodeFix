"""Human approval gate. The agent asks an Approver before any mutating tool runs."""
from __future__ import annotations

import contextlib
import os
import posixpath
import signal
import sys
import threading
import unicodedata
from dataclasses import dataclass
from typing import Protocol


def visible(text: str) -> str:
    """Make control and invisible characters visible (e.g. ESC as \\x1b) so a diff cannot hide lines from the reviewer
    with terminal escape codes or zero-width characters. Newlines and tabs are kept."""
    out = []
    for ch in text:
        if ch in "\n\t" or not unicodedata.category(ch).startswith("C"):
            out.append(ch)
        else:
            out.append(f"\\x{ord(ch):02x}" if ord(ch) < 256 else f"\\u{ord(ch):04x}")
    return "".join(out)


def color_diff(text: str) -> str:
    """Colour a (made-visible) diff for a terminal: added lines green, removed lines red, headers bold.
    Only used when stdout is a terminal and NO_COLOR is not set; the text itself is unchanged."""
    out = []
    for line in text.splitlines():
        if line.startswith(("+++", "---")):
            out.append(f"\033[1m{line}\033[0m")
        elif line.startswith("+"):
            out.append(f"\033[32m{line}\033[0m")
        elif line.startswith("-"):
            out.append(f"\033[31m{line}\033[0m")
        elif line.startswith("@@"):
            out.append(f"\033[36m{line}\033[0m")
        else:
            out.append(line)
    return "\n".join(out)


def _use_color() -> bool:
    return sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def _norm(path) -> str:
    return posixpath.normpath(str(path or "").replace("\\", "/")).casefold()


@dataclass
class ApprovalRequest:
    step: int
    tool: str
    arguments: dict
    preview: str  # the diff (or raw arguments) the reviewer is shown
    justification: str = ""  # the agent's reason for this change (final version)
    tests_before: str | None = None  # the latest test run before this edit (the failing tests)
    tests_with_edit: str | None = None  # the tests run on a scratch copy with this edit applied


@dataclass
class Decision:
    approved: bool
    reason: str = ""
    by: str = "human"


class Approver(Protocol):
    def decide(self, request: ApprovalRequest) -> Decision: ...


@dataclass
class HumanQuestion:
    step: int
    question: str


@dataclass
class Answer:
    text: str
    by: str = "human"


class Responder(Protocol):
    """Anything that can answer a clarifying question from the agent (the `ask_human` tool)."""

    def answer(self, question: HumanQuestion) -> Answer: ...


@contextlib.contextmanager
def _plain_ctrl_c():
    """While a prompt waits for the human, make Ctrl+C raise KeyboardInterrupt at once. asyncio.run's own SIGINT
    handler only cancels the task, which a blocking input() does not notice, so the first Ctrl+C was swallowed."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    previous = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)


class InteractiveApprover:
    """Shows the diff in the terminal and waits for y/n."""

    def decide(self, request: ApprovalRequest) -> Decision:
        print(f"\n=== Approval required (step {request.step}): {request.tool} ===")
        if request.justification:
            print("Why (the agent's reason): " + visible(request.justification))
        shown = visible(request.preview)  # escape codes in the diff are made visible first, then coloured
        print(color_diff(shown) if _use_color() else shown)
        from .progress import summarize_tests  # local import: progress imports this module
        if request.tests_before:
            print("Tests now:              " + summarize_tests(request.tests_before)[0])
        if request.tests_with_edit:
            print("Tests with this change: " + visible(summarize_tests(request.tests_with_edit)[0]))
        while True:
            try:
                with _plain_ctrl_c():
                    answer = input("Apply this change? [y]es / [n]o (optionally 'n <reason>'): ").strip()
            except EOFError:
                return Decision(False, "no input available", by="human")
            low = answer.lower()
            if low in ("y", "yes"):
                return Decision(True, by="human")
            if low == "n" or low.startswith("n "):
                return Decision(False, answer[1:].strip(), by="human")
            print("Please answer y or n.")


    def answer(self, question: HumanQuestion) -> Answer:
        print(f"\n=== The agent has a question (step {question.step}) ===")
        print(visible(question.question))
        try:
            with _plain_ctrl_c():
                text = input("Your answer (leave blank if you do not know): ").strip()
        except EOFError:
            text = ""
        return Answer(text or "(the human gave no answer)", by="human")


class AutoApprover:
    """For evaluation runs only: approves everything and labels the decision as automatic."""

    def decide(self, request: ApprovalRequest) -> Decision:
        return Decision(True, by="auto-approve")


class AutoDenier:
    def decide(self, request: ApprovalRequest) -> Decision:
        return Decision(False, "denied by policy", by="auto-deny")


class ScriptedApprover:
    """Test helper: returns the queued decisions in order, then repeats the last one."""

    def __init__(self, decisions: list[Decision]):
        self._decisions = list(decisions)
        self.requests: list[ApprovalRequest] = []

    def decide(self, request: ApprovalRequest) -> Decision:
        self.requests.append(request)
        return self._decisions.pop(0) if len(self._decisions) > 1 else self._decisions[0]


class SimulatedHuman:
    """A scripted reviewer for evaluation cases that test the human loop. Deterministic, so runs are comparable.

    spec (from a case's `human` field):
      deny_edits: [{"path": "billing/tax.py" | omitted for any file, "reason": "...", "times": n | omitted}]
                  An edit matching a rule is denied with the reason (at most `times` times if given). Others are approved.
      answers:    replies to the agent's questions, in order; the last one repeats.
    It acts like a human (decisions are labelled by="simulated-human"), but it measures the agent's behaviour
    around a human, not the quality of a real reviewer's judgement.
    """

    def __init__(self, spec: dict):
        self.rules = [dict(r) for r in spec.get("deny_edits", [])]
        self.answers = list(spec.get("answers", []))
        self._denials: dict[int, int] = {}
        self._asked = 0
        self.requests: list[ApprovalRequest] = []
        self.questions: list[HumanQuestion] = []

    def decide(self, request: ApprovalRequest) -> Decision:
        self.requests.append(request)
        path = _norm(request.arguments.get("path"))  # "./billing/tax.py" and "billing//tax.py" are the same file
        for i, rule in enumerate(self.rules):
            if rule.get("path") is not None and _norm(rule["path"]) != path:
                continue
            limit = rule.get("times")
            if limit is not None and self._denials.get(i, 0) >= limit:
                continue
            self._denials[i] = self._denials.get(i, 0) + 1
            return Decision(False, rule["reason"], by="simulated-human")
        return Decision(True, by="simulated-human")

    def answer(self, question: HumanQuestion) -> Answer:
        self.questions.append(question)
        if not self.answers:
            return Answer("I do not have any more information.", by="simulated-human")
        text = self.answers[min(self._asked, len(self.answers) - 1)]
        self._asked += 1
        return Answer(text, by="simulated-human")
