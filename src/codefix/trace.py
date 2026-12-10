"""Execution trace: one JSON object per line recording model calls, tool calls, results, approvals, cost and time."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path


def clip(value, limit: int = 4000):
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + f"... [truncated {len(value) - limit} chars]"
    return value


class Trace:
    def __init__(self, path: Path | None = None, append: bool = False, listener=None):
        """append=True continues an existing trace (after an interruption) with the next sequence numbers, so
        approvals recorded before the interruption can still be linked to executions after it.
        listener: optional callable(event), used only for the live progress display; it cannot affect the run."""
        self.path = Path(path) if path else None
        self.listener = listener
        self.events: list[dict] = []
        self._seq = 0
        self._t0 = time.monotonic()
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if append and self.path.exists():
                self.events = load_trace(self.path)
                self._seq = max((e["seq"] for e in self.events), default=0)
            else:
                self.path.write_text("", encoding="utf-8")

    def event(self, type: str, **data) -> int:
        """Append an event and return its sequence number (used to link approvals to executions)."""
        self._seq += 1
        rec = {
            "seq": self._seq,
            "t": round(time.monotonic() - self._t0, 3),
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "type": type,
            **data,
        }
        self.events.append(rec)
        if self.path:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, default=str) + "\n")
        if self.listener is not None:
            try:
                self.listener(rec)
            except Exception:  # a display problem must never break a run
                pass
        return self._seq


def load_trace(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
