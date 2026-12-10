"""Browser review page for `codefix fix --ui` / `codefix resume --ui`.

A small local web server (Python standard library only) shows, on one page:
  * the issue and a live timeline of what the agent is doing;
  * each proposed edit as a diff, BESIDE the agent's reason, the tests before the change and the tests run on a
    scratch copy with the change applied; Approve / Deny (with a reason) buttons;
  * the agent's questions, with an answer box;
  * the final result (status, cost, time, where the trace and patch are).

Security: the server listens on 127.0.0.1 only, every API call must carry a random per-run token, requests whose
Host header is not 127.0.0.1/localhost are refused (DNS rebinding), POSTs must be JSON, and every piece of repository
or model text is inserted into the page as text (textContent), never as HTML.
"""
from __future__ import annotations

import io
import json
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources

from .approval import Answer, ApprovalRequest, Decision, HumanQuestion, _plain_ctrl_c, visible
from .progress import ProgressPrinter, summarize_tests


_PROGRESS_LINE = re.compile(r"^([.FEsxX]+)\s*\[\s*\d+%\]\s*$")


def test_cells(output: str | None) -> str:
    """One character per test, in run order, from pytest's progress lines ('.' pass, 'F' fail, 'E' error,
    's' skipped, 'x'/'X' xfail/xpass). Used to draw one cell per test on the review page."""
    if not output:
        return ""
    return "".join(m.group(1) for line in output.splitlines() if (m := _PROGRESS_LINE.match(line.strip())))


def _tests(output: str | None) -> dict | None:
    if not output:
        return None
    summary, passed = summarize_tests(output)
    return {"summary": visible(summary), "passed": passed, "cells": test_cells(output)[:5000], "output": visible(output)}


def _diff_size(diff: str) -> tuple[int, int, int]:
    files = sum(1 for l in diff.splitlines() if l.startswith("+++ "))
    added = sum(1 for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in diff.splitlines() if l.startswith("-") and not l.startswith("---"))
    return files, added, removed


def _clip(text, n=6000) -> str:
    text = visible(str(text or ""))
    return text if len(text) <= n else text[:n] + f"\n… ({len(text) - n} more characters)"


class _Lines(io.StringIO):
    """Collects the plain-text lines a ProgressPrinter writes, for the page's timeline."""

    def __init__(self, sink: list):
        super().__init__()
        self.sink = sink

    def write(self, text):
        for line in text.splitlines():
            if line.strip() and not line.startswith(("CodeFix", "Issue:")):  # already in the page header
                self.sink.append(line)
        return len(text)

    def isatty(self):
        return False


class ReviewServer:
    def __init__(self, port: int = 0):
        self.token = secrets.token_urlsafe(18)
        self._lock = threading.Lock()
        self._done = threading.Event()
        self.info: dict = {}
        self.timeline: list[str] = []
        self.pending: dict | None = None
        self.history: list[dict] = []  # earlier decisions and answers, shown under the timeline
        self.result: dict | None = None
        self.events: list[dict] = []  # structured, display-safe feed for the page's timeline
        self.meters = {"step": 0, "cost_usd": 0.0, "input_tokens": 0, "output_tokens": 0, "t": 0.0}
        self.files_read: list[str] = []
        self.files_edited: list[str] = []
        self._reply: dict | None = None
        self._next_id = 0
        self._printer = ProgressPrinter(stream=_Lines(self.timeline), color=False)
        handler = _make_handler(self)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, name="codefix-review", daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

    def start(self) -> "ReviewServer":
        self._thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    # ------------------------------------------------------------- fed by the run
    def on_event(self, event: dict) -> None:
        """Trace listener: keeps the timeline and run info up to date. Never raises."""
        try:
            with self._lock:
                if event.get("type") == "run_start":
                    settings = event.get("settings") or {}
                    self.info = {"issue": visible(str(event.get("issue") or "")), "model": event.get("model"),
                                 "sandbox": settings.get("sandbox", "none") if isinstance(settings, dict) else "none",
                                 "variant": event.get("variant")}
                self._printer(event)
                self._feed(event)
        except Exception:
            pass

    def _feed(self, e: dict) -> None:
        """Turn a trace event into a small, display-safe item for the page (all text made visible)."""
        typ, step = e.get("type"), e.get("step")
        m = self.meters
        m["t"] = max(m["t"], float(e.get("t") or 0))
        if step:
            m["step"] = max(m["step"], int(step))
        add = self.events.append
        if typ == "model_call":
            m["cost_usd"] += float(e.get("cost_usd") or 0)
            m["input_tokens"] += int(e.get("input_tokens") or 0)
            m["output_tokens"] += int(e.get("output_tokens") or 0)
            if (e.get("text") or "").strip():
                add({"kind": "thought", "step": step, "text": _clip(e.get("text"), 1500)})
        elif typ == "tool_call" and e.get("tool") not in ("finish", "ask_human"):
            try:
                args = json.loads(e.get("args") or "{}")
            except (TypeError, ValueError):
                args = {}
            safe = {k: _clip(v, 400) for k, v in args.items() if k in ("path", "pattern", "target", "question")}
            if e.get("tool") == "read_file" and args.get("path") and args["path"] not in self.files_read:
                self.files_read.append(visible(str(args["path"])))
            add({"kind": "tool", "tool": visible(str(e.get("tool"))), "step": step, "args": safe, "status": "running"})
        elif typ in ("tool_result", "validation_error", "rule_refused"):
            for item in reversed(self.events):
                if item["kind"] == "tool" and item["tool"] == e.get("tool") and item["status"] == "running":
                    ok = str(e.get("ok")) in ("True", "true")
                    item["status"] = "ok" if ok else "error"
                    out = e.get("output") or ""
                    item["output"] = _clip(out, 6000)
                    if item["tool"] == "run_tests" and ok:
                        item["tests"] = _tests(out)
                        item["tests"].pop("output", None)
                    if item["tool"] == "apply_edit" and ok:
                        path = item["args"].get("path")
                        if path and path not in self.files_edited:
                            self.files_edited.append(path)
                    break
        elif typ == "approval_decision":
            add({"kind": "decision", "step": step, "approved": str(e.get("approved")) in ("True", "true"),
                 "reason": _clip(e.get("reason"), 500), "by": e.get("by")})
        elif typ == "human_question":
            add({"kind": "question", "step": step, "text": _clip(e.get("question"), 600)})
        elif typ == "human_answer":
            add({"kind": "answer", "step": step, "text": _clip(e.get("answer"), 600)})
        elif typ == "action_reused":
            add({"kind": "note", "step": step, "text": f"Reused from before the interruption ({e.get('stage')})"})
        elif typ == "run_resumed":
            add({"kind": "note", "step": step, "text": "Resumed the saved run"})
        elif typ == "run_interrupted":
            add({"kind": "note", "step": step, "text": "Interrupted; progress is saved"})

    def finish(self, state, run_dir) -> None:
        with self._lock:
            self.pending = None
            self.result = {
                "status": state.status, "summary": visible(state.summary or ""), "steps": state.step_count,
                "cost_usd": round(state.cost_usd, 4), "elapsed_s": state.elapsed_s,
                "input_tokens": state.input_tokens, "output_tokens": state.output_tokens,
                "trace": f"{run_dir}/trace.jsonl", "patch": f"{run_dir}/patch.diff",
                "patch_text": _read(f"{run_dir}/patch.diff"),
            }

    def set_issue(self, issue: str) -> None:
        with self._lock:
            self.info.setdefault("issue", visible(issue))

    # ------------------------------------------------------------- waiting for the human
    def _ask(self, item: dict) -> dict:
        with self._lock:
            self._next_id += 1
            item["id"] = self._next_id
            self.pending = item
            self._reply = None
            self._done.clear()
        with _plain_ctrl_c():  # Ctrl+C in the terminal still stops the run (progress is saved)
            while not self._done.wait(0.25):
                pass
        with self._lock:
            reply, self.pending = self._reply, None
        return reply or {}

    def decide(self, request: ApprovalRequest) -> Decision:
        before, after = _tests(request.tests_before), _tests(request.tests_with_edit)
        files, added, removed = _diff_size(request.preview)
        with self._lock:
            answered = any(ev["kind"] == "answer" for ev in self.events)
        newly_failing = 0
        if before and after and len(before["cells"]) == len(after["cells"]):
            newly_failing = sum(1 for b, a in zip(before["cells"], after["cells"]) if b in ".sxX" and a in "FE")
        checks = [  # plain facts the reviewer can verify on the page, not the agent's opinion
            {"ok": bool(before and before["passed"] is False) or answered,
             "text": "Bug reproduced by a failing test" if before and before["passed"] is False
             else ("Bug described by your answer" if answered else "No failing test seen before this edit")},
            {"ok": bool(request.justification), "text": "The agent explained the change" if request.justification
             else "No reason given"},
            {"ok": bool(after and after["passed"]), "text": "All tests pass with the change" if after and after["passed"]
             else ("Tests still fail with the change" if after else "Tests not run on the change")},
            {"ok": newly_failing == 0, "text": "No test that passed before fails now" if newly_failing == 0
             else f"{newly_failing} test(s) that passed before now fail"},
            {"ok": True, "text": f"{files} file, +{added} / -{removed} lines; test files cannot be edited"},
        ]
        reply = self._ask({
            "kind": "approval", "step": request.step, "tool": request.tool,
            "path": visible(str(request.arguments.get("path") or "")),
            "diff": visible(request.preview),
            "justification": visible(request.justification or ""),
            "tests_before": before, "tests_with_edit": after, "checks": checks,
        })
        approved = bool(reply.get("approved"))
        reason = str(reply.get("reason") or "").strip()[:500]
        with self._lock:
            self.history.append({"kind": "approval", "step": request.step, "path": str(request.arguments.get("path")),
                                 "approved": approved, "reason": reason})
        return Decision(approved, "" if approved else reason, by="human")

    def answer(self, question: HumanQuestion) -> Answer:
        reply = self._ask({"kind": "question", "step": question.step, "question": visible(question.question)})
        text = str(reply.get("text") or "").strip()[:2000]
        with self._lock:
            self.history.append({"kind": "question", "step": question.step, "question": visible(question.question),
                                 "answer": text or "(no answer)"})
        return Answer(text or "(the human gave no answer)", by="human")

    # ------------------------------------------------------------- HTTP side
    def snapshot(self) -> dict:
        with self._lock:
            return {"info": self.info, "timeline": self.timeline[-400:], "pending": self.pending,
                    "history": self.history, "result": self.result, "events": self.events[-300:],
                    "meters": {**self.meters, "cost_usd": round(self.meters["cost_usd"], 4)},
                    "files": {"read": self.files_read, "edited": self.files_edited}}

    def reply(self, kind: str, data: dict) -> bool:
        with self._lock:
            if not self.pending or self.pending.get("kind") != kind or data.get("id") != self.pending.get("id"):
                return False  # stale page or double click: ignored
            self._reply = data
            self._done.set()
            return True


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return visible(f.read()[:200_000])
    except OSError:
        return ""


def _page() -> bytes:
    return resources.files("codefix").joinpath("review.html").read_bytes()


def _make_handler(server: ReviewServer):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the terminal clean
            pass

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            return host in ("127.0.0.1", "localhost")

        def _token_ok(self) -> bool:
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            given = self.headers.get("X-CodeFix-Token") or (q.get("t") or [""])[0]
            return secrets.compare_digest(given, server.token)

        def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'self' 'unsafe-inline'; "
                             "style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
                             "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not self._host_ok() or not self._token_ok():
                return self._send(403, b'{"error": "forbidden"}')
            path = self.path.split("?", 1)[0]
            if path == "/":
                return self._send(200, _page(), "text/html; charset=utf-8")
            if path == "/api/state":
                return self._send(200, json.dumps(server.snapshot()).encode())
            self._send(404, b'{"error": "not found"}')

        def do_POST(self):
            if not self._host_ok() or not self._token_ok():
                return self._send(403, b'{"error": "forbidden"}')
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return self._send(415, b'{"error": "json only"}')
            try:
                length = min(int(self.headers.get("Content-Length") or 0), 20_000)
                data = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, json.JSONDecodeError):
                return self._send(400, b'{"error": "bad json"}')
            path = self.path.split("?", 1)[0]
            kind = {"/api/decide": "approval", "/api/answer": "question"}.get(path)
            if not kind or not isinstance(data, dict):
                return self._send(404, b'{"error": "not found"}')
            ok = server.reply(kind, data)
            self._send(200 if ok else 409, json.dumps({"ok": ok}).encode())

    return Handler


def wait_for_close(server: ReviewServer, seconds: float = 1.5) -> None:
    """Give the page a moment to fetch the final result before the process exits."""
    time.sleep(seconds)
