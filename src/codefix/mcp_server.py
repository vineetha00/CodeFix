"""MCP server exposing the sandboxed workspace as tools (stdio transport).

Run by the agent as a subprocess:  python -m codefix.mcp_server --workspace DIR --meta-dir DIR

Read-only tools carry the MCP annotation read_only_hint=True. The agent host treats every tool
WITHOUT that hint as mutating and requires human approval before calling it.
"""
from __future__ import annotations

import argparse
import functools
import json
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .sandbox import DEFAULT_IMAGE, Sandbox
from .workspace import Workspace, WorkspaceError

KNOWN_FAULT_MODES = {"error_once", "timeout_once"}


def guarded(fn):
    """Turn anticipated workspace errors into MCP ToolErrors so the model sees the real message.

    (In MCP 2.x any other exception becomes a generic 'Error executing tool X' with the details withheld.)
    """

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except WorkspaceError as e:
            raise ToolError(str(e)) from None

    return wrapper


class FaultInjector:
    """Deterministic tool failures for evaluation. Spec format: 'tool:mode', e.g. 'run_tests:error_once'."""

    def __init__(self, specs: list[str], meta_dir: Path | None, test_timeout_s: int = 30):
        self.pending: dict[str, str] = {}
        self.fired: list[str] = []
        self.meta_dir = meta_dir
        self.test_timeout_s = test_timeout_s
        fired_file = meta_dir / "faults_fired.json" if meta_dir else None
        if fired_file and fired_file.exists():  # a resumed run: faults that already fired do not fire again
            self.fired = json.loads(fired_file.read_text(encoding="utf-8"))
        for spec in specs:
            tool, _, mode = spec.partition(":")
            if mode not in KNOWN_FAULT_MODES:
                raise ValueError(f"unknown fault spec '{spec}'")
            if spec not in self.fired:
                self.pending[tool] = mode

    def check(self, tool: str) -> None:
        mode = self.pending.pop(tool, None)
        if mode is None:
            return
        self.fired.append(f"{tool}:{mode}")
        if self.meta_dir:
            (self.meta_dir / "faults_fired.json").write_text(json.dumps(self.fired), encoding="utf-8")
        if mode == "error_once":
            raise ToolError("simulated failure: the test runner crashed (exit status 139)")
        raise ToolError(f"test run timed out after {self.test_timeout_s}s (simulated)")


def build_server(ws: Workspace, faults: FaultInjector) -> MCPServer:
    server = MCPServer("codefix-workspace", log_level="WARNING")
    read_only = ToolAnnotations(read_only_hint=True)
    mutating = ToolAnnotations(read_only_hint=False, destructive_hint=True)

    @server.tool(annotations=read_only)
    @guarded
    def list_files() -> str:
        """List every file in the repository (relative paths)."""
        faults.check("list_files")
        return ws.list_files()

    @server.tool(annotations=read_only)
    @guarded
    def read_file(path: str, start_line: int = 1, end_line: int | None = None) -> str:
        """Read a text file with line numbers. Optionally restrict to start_line..end_line (1-indexed, inclusive)."""
        faults.check("read_file")
        return ws.read_file(path, start_line, end_line)

    @server.tool(annotations=read_only)
    @guarded
    def search_code(pattern: str, glob: str = "*.py") -> str:
        """Search files whose name matches `glob` for a regular expression. Returns path:line: text."""
        faults.check("search_code")
        return ws.search_code(pattern, glob)

    @server.tool(annotations=read_only)
    @guarded
    def run_tests(target: str = "tests") -> str:
        """Run pytest on 'tests' (default) or a path inside tests/. Returns the exit code and pytest output."""
        faults.check("run_tests")
        return ws.run_tests(target)

    @server.tool(annotations=read_only)
    @guarded
    def preview_edit(path: str, old: str, new: str) -> str:
        """Validate an edit and return its diff WITHOUT applying it. Use apply_edit to make the change."""
        return ws.preview_edit(path, old, new)

    @server.tool(annotations=mutating)
    @guarded
    def apply_edit(path: str, old: str, new: str, justification: str = "") -> str:
        """Replace exactly one occurrence of `old` with `new` in an existing .py file (not under tests/).
        A human reviewer must approve every call. `old` must match the file exactly and be unique.
        `justification` is shown to the reviewer: the failing test or human answer that shows the bug, where any
        value you use comes from, and why this change fixes it."""
        faults.check("apply_edit")
        return ws.apply_edit(path, old, new)

    @server.tool(annotations=read_only)
    @guarded
    def try_edit(path: str, old: str, new: str) -> str:
        """HOST ONLY (not offered to the model): run the tests on a scratch copy with the edit applied, so the
        reviewer sees the result before approving. The workspace is not changed."""
        faults.check("try_edit")
        return ws.try_edit(path, old, new)

    return server


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--meta-dir", default=None)
    parser.add_argument("--faults", default="")
    parser.add_argument("--test-timeout", type=int, default=30)
    parser.add_argument("--sandbox", choices=["none", "docker"], default="none")
    parser.add_argument("--sandbox-image", default=None)
    args = parser.parse_args()
    meta = Path(args.meta_dir) if args.meta_dir else None
    specs = [s for s in args.faults.split(",") if s]
    sandbox = Sandbox(kind=args.sandbox, image=args.sandbox_image or DEFAULT_IMAGE)
    ws = Workspace(Path(args.workspace), test_timeout_s=args.test_timeout, sandbox=sandbox)
    build_server(ws, FaultInjector(specs, meta, args.test_timeout)).run()


if __name__ == "__main__":
    main()
