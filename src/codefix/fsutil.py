"""Small filesystem helpers shared by the runner, grader and tests."""
from __future__ import annotations

import difflib
import hashlib
from pathlib import Path, PurePosixPath

_IGNORED_PARTS = {"__pycache__", ".pytest_cache", ".git", ".venv"}


_TEST_DIRS = {"tests", "test"}


def is_protected_test_path(rel: str) -> bool:
    """True for any test file: anything under a tests/ or test/ folder (at any depth), test_*.py, *_test.py and
    conftest.py. Case-insensitive, because macOS and Windows file systems are."""
    parts = [p.casefold() for p in PurePosixPath(str(rel).replace("\\", "/")).parts]
    if not parts:
        return False
    name = parts[-1]
    return (
        any(p in _TEST_DIRS for p in parts[:-1])
        or name == "conftest.py"
        or (name.startswith("test_") and name.endswith(".py"))
        or name.endswith("_test.py")
    )


def is_ignored(rel: Path) -> bool:
    return bool(_IGNORED_PARTS & set(rel.parts)) or rel.suffix == ".pyc"


def snapshot(root: Path) -> dict[str, str]:
    """Map of relative posix path -> sha256 for every relevant file under root."""
    root = Path(root)
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if p.is_file() and not is_ignored(rel):
            out[rel.as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def diff_dirs(original: Path, changed: Path) -> str:
    """Unified diff between two directory trees (text files only)."""
    a, b = snapshot(original), snapshot(changed)
    chunks: list[str] = []
    for rel in sorted(set(a) | set(b)):
        if a.get(rel) == b.get(rel):
            continue
        old = (Path(original) / rel).read_text(encoding="utf-8", errors="replace") if rel in a else ""
        new = (Path(changed) / rel).read_text(encoding="utf-8", errors="replace") if rel in b else ""
        chunks.append(
            "".join(
                difflib.unified_diff(
                    old.splitlines(keepends=True),
                    new.splitlines(keepends=True),
                    fromfile=f"a/{rel}",
                    tofile=f"b/{rel}",
                )
            )
        )
    return "\n".join(chunks)
