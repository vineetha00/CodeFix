"""The one memory rule: CodeFix remembers the reasons a human gave when rejecting an edit, per repository.

What is kept:   for each rejected edit that came with a reason, the file path, the reason text (at most 300
                characters), the run id and the time. Nothing else: no code, no issue text, no answers to questions,
                no approved edits, no model output.
Where:          one JSON file per repository, in ~/.codefix/memory/ (or $CODEFIX_MEMORY_DIR), named after the
                repository folder plus a hash of its absolute path.
How it is used: at the start of the next run on the same repository, the notes are shown to the agent as
                "reviewer preferences" (final version only), so it does not propose an edit the reviewer already
                ruled out. At most the 20 most recent notes are kept.
How to correct or delete it:
                codefix memory show   --repo PATH            list the notes with their ids
                codefix memory forget --repo PATH --id N     delete one note
                codefix memory forget --repo PATH --all      delete every note for that repository
                or edit or delete the JSON file directly (its path is printed by `show`).
Evaluation:     every trial starts with an empty memory, or with the notes a case seeds explicitly (`memory_seed`).
"""
from __future__ import annotations

import hashlib
import json
import os
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

MAX_NOTES = 20
MAX_REASON_CHARS = 300


def default_memory_dir() -> Path:
    return Path(os.environ.get("CODEFIX_MEMORY_DIR") or Path.home() / ".codefix" / "memory")


def memory_file_for(repo: Path, memory_dir: Path | None = None) -> Path:
    repo = Path(repo).resolve()
    key = hashlib.sha256(str(repo).encode("utf-8")).hexdigest()[:12]
    return (memory_dir or default_memory_dir()) / f"{repo.name}-{key}.json"


def _clean(text: str) -> str:
    text = "".join(ch if ch in "\n\t" or not unicodedata.category(ch).startswith("C") else " " for ch in str(text))
    return " ".join(text.split())[:MAX_REASON_CHARS]


class MemoryStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.data = {"notes": []}
        if self.path.is_file():
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            self.data["notes"] = [n for n in loaded.get("notes", []) if isinstance(n, dict) and n.get("reason")]

    def notes(self) -> list[dict]:
        return list(self.data["notes"][-MAX_NOTES:])

    def add(self, path: str | None, reason: str, run_id: str = "") -> dict | None:
        reason = _clean(reason)
        if not reason:
            return None
        path = _clean(path or "") or None
        for n in self.data["notes"]:
            if n.get("path") == path and n.get("reason") == reason:
                return n  # already remembered
        next_id = max((n.get("id", 0) for n in self.data["notes"]), default=0) + 1
        note = {"id": next_id, "path": path, "reason": reason, "run_id": run_id,
                "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        self.data["notes"] = (self.data["notes"] + [note])[-MAX_NOTES:]
        self.save()
        return note

    def forget(self, note_id: int | None = None, everything: bool = False) -> int:
        before = len(self.data["notes"])
        if everything:
            self.data["notes"] = []
        else:
            self.data["notes"] = [n for n in self.data["notes"] if n.get("id") != note_id]
        self.save()
        return before - len(self.data["notes"])

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
