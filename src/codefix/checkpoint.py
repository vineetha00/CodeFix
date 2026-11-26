"""Save progress and resume after an interruption without repeating completed actions.

Two files in the run folder make this work:

* checkpoint.json  the conversation so far, the next step number and any half-finished turn (the model's reply and
                   the tool results already produced for it). Rewritten atomically after every model call and every
                   tool result, so a crash loses at most the tool call that was running.
* actions.jsonl    a write-ahead journal of every action with a side effect or a human in the loop, keyed by an
                   action id (step and tool-call id). For an edit it records the human's decision, then "started"
                   with a fingerprint of the target file, then "done" with the result. For a question it records
                   the answer. Each line is flushed to disk before the action goes ahead.

On resume, a journal entry is reused instead of acting again: a recorded decision is not asked for again, a recorded
answer is not asked for again, and a "done" edit is not applied again. If an edit is "started" but not "done", the
file fingerprint tells whether the write happened before the crash; only if it did not is the edit applied (once).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

CHECKPOINT_VERSION = 1


class Interrupted(Exception):
    """The run stopped part-way (Ctrl+C, a crash, or an injected interruption in evaluation). It can be resumed."""


def save_checkpoint(path: Path | None, data: dict) -> None:
    if not path:
        return
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": CHECKPOINT_VERSION, **data}, default=str), encoding="utf-8")
    os.replace(tmp, path)  # atomic: a reader never sees a half-written checkpoint


def load_checkpoint(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("version") != CHECKPOINT_VERSION:
        raise ValueError(f"unsupported checkpoint version {data.get('version')}")
    return data


def file_fingerprint(path: Path) -> str | None:
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


class Journal:
    """Append-only, flushed-to-disk log of side-effecting actions, keyed by (action id, kind)."""

    def __init__(self, path: Path | None):
        self.path = Path(path) if path else None
        self.entries: dict[tuple[str, str], dict] = {}
        if self.path and self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self.entries[(rec["action"], rec["kind"])] = rec

    def get(self, action: str, kind: str) -> dict | None:
        return self.entries.get((action, kind))

    def record(self, action: str, kind: str, **data) -> dict:
        rec = {"action": action, "kind": kind, **data}
        self.entries[(action, kind)] = rec
        if self.path:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, default=str) + "\n")
                f.flush()
                os.fsync(f.fileno())
        return rec


INTERRUPT_POINTS = {"before_edit", "after_edit", "after_answer"}


class Interrupter:
    """Deterministic interruptions for evaluation, e.g. fault 'interrupt:after_edit'. Each fires once per run;
    the fired list is saved in the checkpoint so a resumed run does not fire it again."""

    def __init__(self, specs: list[str], fired: list[str]):
        self.fired = fired
        self.pending = set()
        for spec in specs:
            if spec.startswith("interrupt:"):
                point = spec.split(":", 1)[1]
                if point not in INTERRUPT_POINTS:
                    raise ValueError(f"unknown interruption point '{point}' (known: {sorted(INTERRUPT_POINTS)})")
                if spec not in fired:
                    self.pending.add(point)

    def maybe(self, point: str) -> None:
        if point in self.pending:
            self.pending.discard(point)
            self.fired.append(f"interrupt:{point}")
            raise Interrupted(f"simulated interruption at {point}")


def split_faults(faults: list[str] | None) -> tuple[list[str], list[str]]:
    """(tool faults for the MCP server, interruption specs for the agent)."""
    faults = faults or []
    return [f for f in faults if not f.startswith("interrupt:")], [f for f in faults if f.startswith("interrupt:")]
