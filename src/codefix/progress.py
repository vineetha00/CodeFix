"""Live, plain-English progress for `codefix fix` and `codefix resume`: one short line per step, so the person can see
what the agent is doing while it works (reading a file, running the tests, proposing an edit, waiting for approval).

It only reads trace events; it never changes what the agent does. Colour is used only on a terminal, and never when
NO_COLOR is set. Evaluation runs do not use it, so their output and results are unchanged.
"""
from __future__ import annotations

import ast
import json
import os
import re
import sys

from .approval import visible

_TESTS = re.compile(r"(\d+) (failed|passed|errors?)")
_FAILED_LINE = re.compile(r"^(?:FAILED|ERROR) ([^\s\[]+(?:\[[^\]]*\])?)", re.M)          # short summary: FAILED tests/x.py::test_y
_FAIL_HEADER = re.compile(r"^_{3,} (\S+) _{3,}$", re.M)              # section header: ____ test_y ____


def _args(value) -> dict:
    """Tool arguments arrive as a JSON string (or a dict)."""
    if isinstance(value, dict):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        try:
            return ast.literal_eval(value)
        except (ValueError, SyntaxError):
            return {}


def _one_line(text, limit: int = 110) -> str:
    s = " ".join(visible(str(text or "")).split())  # never let repo or model text send terminal escape codes
    return s if len(s) <= limit else s[: limit - 1] + "…"


def summarize_tests(output: str) -> tuple[str, bool | None]:
    """'exit code: 1 ... 1 failed, 26 passed in 0.04s' -> ('1 failed, 26 passed', False)."""
    m = re.match(r"exit code: (\d+)", output or "")
    code = int(m.group(1)) if m else None
    counts = {}
    for n, word in _TESTS.findall(output or ""):
        counts[word.rstrip("s") if word.startswith("error") else word] = int(n)
    parts = [f"{counts[k]} {k if k != 'error' else 'errors'}" for k in ("failed", "error", "passed") if counts.get(k)]
    text = ", ".join(parts) or (f"exit code {code}" if code is not None else "no result")
    if code == 0:
        return text, True
    names = [n.split("::")[-1] for n in _FAILED_LINE.findall(output or "")] or _FAIL_HEADER.findall(output or "")
    if names:
        text += f" ({_one_line(names[0], 70)}" + (f" and {len(names) - 1} more" if len(names) > 1 else "") + ")"
    return text, (False if code is not None else None)


class ProgressPrinter:
    def __init__(self, stream=None, color: bool | None = None):
        self.stream = stream or sys.stdout
        if color is None:
            color = hasattr(self.stream, "isatty") and self.stream.isatty() and not os.environ.get("NO_COLOR")
        self.color = color
        self._pending: dict[str, dict] = {}   # action id -> tool_call event, to describe its result

    # ------------------------------------------------------------------ output helpers
    def _c(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.color else text

    def _line(self, text: str) -> None:
        print(text, file=self.stream, flush=True)

    def ok(self, text):   return self._c("32", text)     # green
    def bad(self, text):  return self._c("31", text)     # red
    def warn(self, text): return self._c("33", text)     # yellow
    def dim(self, text):  return self._c("2", text)
    def bold(self, text): return self._c("1", text)

    # ------------------------------------------------------------------ events
    def __call__(self, event: dict) -> None:
        try:
            handler = getattr(self, "on_" + event.get("type", ""), None)
            if handler:
                handler(event)
        except Exception:  # a display problem must never stop a run
            pass

    def on_run_start(self, e):
        settings = _args(e.get("settings"))
        where = "in the Docker sandbox" if settings.get("sandbox") == "docker" else "on this machine"
        self._line(self.bold("CodeFix") + self.dim(f" · {e.get('model')} · tests run {where}"))
        self._line(self.dim(f"Issue: {_one_line(e.get('issue'), 100)}"))
        notes = int(e.get("memory_notes") or 0)
        if notes:
            self._line(self.dim(f"Using {notes} remembered reviewer note{'s' if notes != 1 else ''} for this repository"))

    def on_run_resumed(self, e):
        self._line(self.warn("↻ Resuming the saved run: approvals, answers and edits already made are "
                             f"reused, not repeated"))

    def on_model_call(self, e):
        text = _one_line(e.get("text"), 100)
        if text:
            self._line(self.dim(f"  “{text}”"))

    def on_tool_call(self, e):
        name, a = e.get("tool"), _args(e.get("args"))
        step = self.dim(f"[step {e.get('step')}] ")
        if name in ("finish", "ask_human"):
            return
        self._pending[e.get("action", "")] = e
        if name == "list_files":
            self._line(step + "Listing the repository's files")
        elif name == "read_file":
            self._line(step + f"Reading {_one_line(a.get('path') or 'a file', 80)}")
        elif name == "search_code":
            self._line(step + f"Searching the code for '{_one_line(a.get('pattern'), 40)}'")
        elif name == "run_tests":
            self._line(step + "Running the tests" + (f" in {_one_line(a['target'], 60)}" if a.get("target") else ""))
        elif name == "preview_edit":
            self._line(step + f"Previewing an edit to {_one_line(a.get('path') or 'a file', 80)}")
        elif name == "apply_edit":
            self._line(step + f"Proposing an edit to {_one_line(a.get('path') or 'a file', 80)}")
        else:
            self._line(step + f"Calling {_one_line(name, 40)}")

    def on_tool_result(self, e):
        name, out = e.get("tool"), e.get("output") or ""
        if name == "finish":
            return
        if str(e.get("ok")) in ("False", "false"):
            if name == "apply_edit" and "DENIED" in out:
                return  # the denial line already said so
            self._line("    " + self.bad("✗ " + _one_line(out, 100)))
            return
        if name == "run_tests":
            text, passed = summarize_tests(out)
            mark = self.ok("✓ " + text) if passed else (self.bad("✗ " + text) if passed is False else text)
            self._line("    " + mark)
        elif name == "apply_edit":
            self._line("    " + self.ok("✓ edit applied"))
        elif name == "search_code":
            hits = [l for l in out.splitlines() if l.strip()]
            self._line("    " + self.dim(f"{len(hits)} match{'es' if len(hits) != 1 else ''}"))

    def on_approval_request(self, e):
        if e.get("justification"):
            self._line("    " + self.dim("why: ") + _one_line(e["justification"], 160))
        if e.get("tests_with_edit"):
            text, passed = summarize_tests(e["tests_with_edit"])
            mark = self.ok("✓ " + text) if passed else self.bad("✗ " + text)
            self._line("    " + self.dim("tests with this change (scratch copy): ") + mark)
        self._line("    " + self.warn("⏸ needs approval before anything is changed"))

    def on_approval_decision(self, e):
        approved = str(e.get("approved")) in ("True", "true")
        by = "automatically (--approve auto)" if e.get("by") == "auto-approve" else "by you"
        if approved:
            self._line("    " + self.ok(f"✓ approved {by}"))
        else:
            reason = f": {_one_line(e.get('reason'), 120)}" if e.get("reason") else ""
            self._line("    " + self.bad(f"✗ denied{reason}") + self.dim(" (the agent is told why)"))

    def on_rule_refused(self, e):
        self._line("    " + self.warn("⛔ refused before review: no failing test or answer yet"))

    def on_human_question(self, e):
        self._line(self.dim(f"[step {e.get('step')}] ") + "Asking you a question")

    def on_human_answer(self, e):
        self._line("    " + self.dim("↳ answer recorded"))

    def on_action_reused(self, e):
        what = {"approval": "your earlier decision", "answer": "your earlier answer",
                "done": "the edit already applied", "started_and_written": "the edit already written"}.get(e.get("stage"), "saved work")
        self._line("    " + self.warn(f"↻ reusing {what} (not repeated)"))

    def on_validation_error(self, e):
        self._line("    " + self.warn(f"! the model sent invalid arguments to {e.get('tool')}; it was asked to fix them"))

    def on_tool_skipped(self, e):
        self._line("    " + self.dim(f"- skipped {e.get('tool')}: {_one_line(e.get('reason') or e.get('output'), 80)}"))

    def on_run_interrupted(self, e):
        self._line(self.warn(f"⏸ Interrupted at step {e.get('step')}; progress is saved"))

    def on_run_stopped(self, e):
        self._line(self.bad(f"■ Stopped: {_one_line(e.get('reason') or e.get('status'), 100)}"))

    def on_run_error(self, e):
        self._line(self.bad(f"✗ Error: {_one_line(e.get('error'), 100)}"))

    # ------------------------------------------------------------------ final summary
    def summary(self, state, run_dir) -> None:
        status = state.status
        paint = {"fixed": self.ok, "needs_info": self.warn, "interrupted": self.warn}.get(status, self.bad)
        label = {"fixed": "Fixed", "needs_info": "Needs more information", "interrupted": "Paused",
                 "cannot_fix": "Could not fix", "limit_reached": "Stopped: step, cost or time limit reached",
                 "error": "Error"}.get(status, status)
        self._line("")
        self._line(paint(self.bold(f"■ {label}")) + self.dim(
            f"  ·  {state.step_count} steps  ·  ${state.cost_usd:.4f}  ·  {state.elapsed_s:.1f}s  ·  "
            f"{state.input_tokens:,} in / {state.output_tokens:,} out tokens"))
        if state.summary:
            self._line(f"  {state.summary}")
        self._line(self.dim(f"  Trace:  {run_dir}/trace.jsonl   (step-by-step:  python scripts/show_trace.py {run_dir}/trace.jsonl)"))
        self._line(self.dim(f"  Patch:  {run_dir}/patch.diff     Changed files:  {run_dir}/workspace/"))
        if status == "interrupted":
            self._line(self.warn(f"  Progress is saved. Continue with:  codefix resume {run_dir}"))
