# Architecture

First-version block diagram. Arrows are labeled with what moves along them. Human points are the
diamonds: approval of every edit, and the optional `ask_human` question (a PNG copy is in `docs/architecture.png`); the only mutating tool is `apply_edit`.

```mermaid
flowchart TD
    User["User at the terminal"] <-->|"repo path and issue in; status, summary, patch.diff out"| CLI["Command line: codefix fix or codefix eval"]
    Harness["Evaluation harness: AutoApprover for c01-c20, scripted SimulatedHuman for c21-c26"] -->|"automatic or scripted approve or deny"| Approval
    Harness -->|"scripted answers to questions"| Ask
    CLI <-->|"issue, settings and limits in; final state out"| Agent["Agent loop: chooses next tool, validates arguments, enforces step, cost and time limits"]

    Agent <-->|"messages, tool schemas, tool results"| Model["Claude through the Anthropic API"]
    Agent <-->|"progress saved after every tool call"| State[("state.json")]
    Agent -->|"every model call, tool call, result, cost and time"| Trace[("trace.jsonl")]

    Agent -->|"validated read-only tool calls"| MCPClient["MCP client"]
    Agent -->|"finish: final status and summary"| State
    MCPClient <-->|"stdio JSON-RPC: call tool, result or error"| MCPServer["MCP server: list_files, read_file, search_code, run_tests, preview_edit, apply_edit"]
    MCPServer <-->|"path-checked reads and exact string edits"| Repo[("Repository copy under runs")]
    MCPServer -->|"pytest subprocess with timeout and no API keys"| Tests["Visible tests"]

    Agent -->|"proposed apply_edit and its diff"| Approval{"Human approval"}
    User -->|"approve or deny with reason"| Approval
    Approval -->|"approved: call apply_edit"| MCPClient
    Approval -->|"denied: reason returned to the model"| Agent

    Agent -->|"ask_human: one specific question"| Ask{"Human answer"}
    User -->|"typed answer, or 'I do not know'"| Ask
    Ask -->|"answer returned to the model"| Agent

    Trace -->|"approval order, questions, cost, time"| Eval["Evaluation: graders, pass at k, pass hat k, cost, time"]
    Hidden[("Hidden tests, grader only")] -->|"run on a copy of the patched files"| Eval
    Repo -->|"patched files"| Eval
    Eval -->|"PASS or FAIL per trial"| Results[("results folder")]

    Baseline["Baseline: one model call, no tools"] -->|"proposed edits through the same approval gate"| Approval
    Baseline <-->|"issue and all .py files, JSON reply"| Model

    classDef interface fill:#dbeafe,stroke:#2563eb,color:#172554;
    classDef agent fill:#ede9fe,stroke:#7c3aed,color:#3b0764;
    classDef tool fill:#cffafe,stroke:#0891b2,color:#164e63;
    classDef storage fill:#dcfce7,stroke:#16a34a,color:#14532d;
    classDef approval fill:#fef3c7,stroke:#d97706,color:#78350f;
    classDef evaluation fill:#fce7f3,stroke:#db2777,color:#831843;

    class User,CLI,Harness interface;
    class Agent,Model,Baseline agent;
    class MCPClient,MCPServer,Tests tool;
    class State,Trace,Repo,Hidden,Results storage;
    class Approval,Ask approval;
    class Eval evaluation;
```

## Where each required behavior lives

| Requirement | Where |
|---|---|
| Two or more tools, one via MCP | `src/codefix/mcp_server.py` (six MCP tools) and the local `finish` tool in `agent.py` |
| Explicit state | `RunState` in `state.py`, saved to `state.json` after each tool call |
| Argument checks, tool-error handling, limits | `Agent._dispatch` and `Agent._loop` in `agent.py` |
| Execution trace with cost and time | `trace.py`, `accounting.py`; written to `trace.jsonl` |
| Human approval before changes | `Agent._dispatch` + `approval.py`; mutating = any MCP tool without `read_only_hint` |
| Human answers questions | `ask_human` local tool in `agent.py` (`Agent._ask_human`); offered only when a human can answer; max 3 per run |
| Human loop in evaluation | `SimulatedHuman` in `approval.py`, the `human` field of `evals/cases/c21-c26` (split `hitl`) |
| Baseline | `baseline.py` |
| Evaluation | `grading.py`, `evalrun.py`, cases in `evals/cases/` |
