"""Sandboxed operations on one repository copy.

Every path the model supplies is untrusted. The rules enforced here:
  * paths must be relative and stay inside the workspace (no '..', no symlink escape);
  * only existing .py files can be edited, and never anything under tests/ or conftest.py;
  * an edit is an exact, unique string replacement (no shell, no file creation or deletion);
  * tests run with a timeout and a scrubbed environment (no API keys), either as a child process or, with
    --sandbox docker, in a locked-down container (see sandbox.py).
"""
from __future__ import annotations

import difflib
import fnmatch
import os
import re
import shutil
import sys
from pathlib import Path, PurePosixPath

from .fsutil import is_ignored, is_protected_test_path
from .sandbox import Sandbox, SandboxError, SandboxTimeout, host_env

MAX_READ_BYTES = 200_000
MAX_OUTPUT_CHARS = 6_000
MAX_SEARCH_HITS = 50


class WorkspaceError(ValueError):
    """A rejected or failed workspace operation. The message is shown to the model."""


def scrubbed_env() -> dict[str, str]:
    """Minimal environment for child processes. Never forwards ANTHROPIC_API_KEY or other secrets."""
    return host_env()


def _clip(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n... [truncated {len(text) - limit} chars]"


class Workspace:
    def __init__(self, root: Path, test_timeout_s: int = 30, sandbox: Sandbox | None = None):
        self.root = Path(root).resolve()
        self.test_timeout_s = test_timeout_s
        self.sandbox = sandbox or Sandbox()

    # ---- path handling -------------------------------------------------
    def resolve(self, rel: str) -> Path:
        if not isinstance(rel, str) or not rel.strip():
            raise WorkspaceError("path must be a non-empty string")
        p = PurePosixPath(rel.replace("\\", "/"))
        if p.is_absolute() or ".." in p.parts or re.match(r"^[A-Za-z]:", rel):
            raise WorkspaceError(f"path '{rel}' must be relative and stay inside the repository")
        full = (self.root / Path(*p.parts)).resolve()
        try:
            full.relative_to(self.root)
        except ValueError:
            raise WorkspaceError(f"path '{rel}' resolves outside the repository") from None
        return full

    def _rel(self, full: Path) -> str:
        return full.relative_to(self.root).as_posix()

    # ---- read-only tools -----------------------------------------------
    def list_files(self) -> str:
        files = [
            p.relative_to(self.root).as_posix()
            for p in sorted(self.root.rglob("*"))
            if p.is_file() and not is_ignored(p.relative_to(self.root))
        ]
        return "\n".join(files) if files else "(no files)"

    def read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        full = self.resolve(path)
        if not full.is_file():
            raise WorkspaceError(f"file not found: {path}")
        if full.stat().st_size > MAX_READ_BYTES:
            raise WorkspaceError(f"file too large to read ({full.stat().st_size} bytes)")
        if start_line < 1 or (end_line is not None and end_line < start_line):
            raise WorkspaceError("invalid line range")
        lines = full.read_text(encoding="utf-8", errors="replace").splitlines()
        chunk = lines[start_line - 1 : end_line]
        numbered = [f"{i:>4} | {line}" for i, line in enumerate(chunk, start=start_line)]
        return _clip("\n".join(numbered) if numbered else "(empty range)")

    def search_code(self, pattern: str, glob: str = "*.py") -> str:
        try:
            rx = re.compile(pattern)
        except re.error as e:
            raise WorkspaceError(f"invalid regular expression: {e}") from None
        hits: list[str] = []
        for p in sorted(self.root.rglob("*")):
            rel = p.relative_to(self.root)
            if not p.is_file() or is_ignored(rel) or not fnmatch.fnmatch(p.name, glob):
                continue
            for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{rel.as_posix()}:{n}: {line.strip()}")
                    if len(hits) >= MAX_SEARCH_HITS:
                        return "\n".join(hits) + f"\n... stopped after {MAX_SEARCH_HITS} matches"
        return "\n".join(hits) if hits else "no matches"

    def run_tests(self, target: str = "tests") -> str:
        full = self.resolve(target)
        rel = self._rel(full)
        if rel != "tests" and not rel.startswith("tests/"):
            raise WorkspaceError("target must be 'tests' or a path inside tests/")
        if not full.exists():
            raise WorkspaceError(f"test target not found: {target}")
        try:
            code, out = self.sandbox.run_pytest(self.root, [rel], timeout=self.test_timeout_s)
        except SandboxTimeout:
            raise WorkspaceError(f"test run timed out after {self.test_timeout_s}s") from None
        except SandboxError as e:
            raise WorkspaceError(f"the test sandbox is unavailable, so no tests ran: {e}") from None
        return _clip(f"exit code: {code}\n{out}")

    # ---- edits (mutating) ----------------------------------------------
    def _check_editable(self, path: str) -> Path:
        full = self.resolve(path)
        rel = self._rel(full)
        if not full.is_file():
            raise WorkspaceError(f"file not found: {path} (new files cannot be created)")
        if full.suffix != ".py":
            raise WorkspaceError("only .py files can be edited")
        if is_protected_test_path(rel):
            raise WorkspaceError("test files (tests/, test_*.py, *_test.py, conftest.py) are read-only; fix the source code instead")
        return full

    def _plan_edit(self, path: str, old: str, new: str) -> tuple[Path, str, str]:
        full = self._check_editable(path)
        if not old:
            raise WorkspaceError("'old' must be a non-empty string")
        if old == new:
            raise WorkspaceError("'old' and 'new' are identical")
        text = full.read_bytes().decode("utf-8")
        count = text.count(old)
        if count == 0:
            raise WorkspaceError("'old' text not found; it must match the file exactly, including whitespace")
        if count > 1:
            raise WorkspaceError(f"'old' text matches {count} places; include more surrounding context to make it unique")
        return full, text, text.replace(old, new, 1)

    def preview_edit(self, path: str, old: str, new: str) -> str:
        """Validate an edit and return its unified diff without changing anything."""
        _, text, updated = self._plan_edit(path, old, new)
        diff = difflib.unified_diff(
            text.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
        )
        return "".join(diff)

    def apply_edit(self, path: str, old: str, new: str) -> str:
        full, _, updated = self._plan_edit(path, old, new)
        full.write_bytes(updated.encode("utf-8"))
        return f"Edit applied to {path} (1 replacement)."

    # ---- host-only check shown to the reviewer -------------------------
    def try_edit(self, path: str, old: str, new: str, target: str = "tests") -> str:
        """Run the tests on a scratch copy with the edit applied, so the reviewer can see the result BEFORE
        approving. The real workspace is not touched. The scratch copy sits next to the workspace (inside the
        run folder), so the Docker sandbox can mount it like the workspace."""
        self._plan_edit(path, old, new)  # same validation as apply_edit
        scratch = self.root.parent / ".trial"
        if scratch.exists():
            shutil.rmtree(scratch)
        shutil.copytree(self.root, scratch, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc"))
        try:
            trial = Workspace(scratch, self.test_timeout_s, self.sandbox)
            trial.apply_edit(path, old, new)
            return trial.run_tests(target)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
