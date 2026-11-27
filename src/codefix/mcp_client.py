"""MCP client: starts the workspace server over stdio and exposes its tools to the agent."""
from __future__ import annotations

import sys
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path

from mcp import ClientSession, types
from mcp.client.stdio import StdioServerParameters, stdio_client

from .sandbox import Sandbox


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict
    read_only: bool  # False (or unknown) means the host must get human approval first

    def as_anthropic(self) -> dict:
        return {"name": self.name, "description": self.description, "input_schema": self.input_schema}


@dataclass
class ToolOutput:
    ok: bool
    text: str


class McpWorkspaceClient:
    def __init__(self, workspace: Path, meta_dir: Path, faults: list[str] | None = None, test_timeout_s: int = 30,
                 sandbox: Sandbox | None = None):
        self.sandbox = sandbox or Sandbox()
        self.workspace = Path(workspace)
        self.meta_dir = Path(meta_dir)
        self.faults = faults or []
        self.test_timeout_s = test_timeout_s
        self.tools: dict[str, ToolSpec] = {}
        self._stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None

    async def __aenter__(self) -> "McpWorkspaceClient":
        self.meta_dir.mkdir(parents=True, exist_ok=True)
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m", "codefix.mcp_server",
                "--workspace", str(self.workspace),
                "--meta-dir", str(self.meta_dir),
                "--faults", ",".join(self.faults),
                "--test-timeout", str(self.test_timeout_s),
                "--sandbox", self.sandbox.kind,
                "--sandbox-image", self.sandbox.image,
            ],
        )
        self._stack = AsyncExitStack()
        try:
            read, write = await self._stack.enter_async_context(stdio_client(params))
            self._session = await self._stack.enter_async_context(ClientSession(read, write))
            await self._session.initialize()
            listed = await self._session.list_tools()
        except BaseException:
            await self._stack.aclose()
            raise
        for t in listed.tools:
            ann = t.annotations
            self.tools[t.name] = ToolSpec(
                name=t.name,
                description=t.description or "",
                input_schema=t.input_schema,
                read_only=bool(ann and ann.read_only_hint),
            )
        return self

    async def __aexit__(self, *exc) -> None:
        if self._stack:
            await self._stack.aclose()

    async def call(self, name: str, arguments: dict) -> ToolOutput:
        assert self._session is not None, "client not started"
        try:
            res = await self._session.call_tool(name, arguments)
        except Exception as e:  # transport-level or protocol error
            return ToolOutput(False, f"tool call failed: {type(e).__name__}: {e}")
        if not isinstance(res, types.CallToolResult):
            return ToolOutput(False, f"unexpected MCP result type: {type(res).__name__}")
        text = "\n".join(c.text for c in res.content if isinstance(c, types.TextContent))
        return ToolOutput(not res.is_error, text)
