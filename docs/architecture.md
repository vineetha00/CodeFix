# Architecture

Final-version block diagram. Arrows are labeled with what moves along them. Human points are the diamonds: approval
of every edit and the optional `ask_human` question. The only tool that changes anything is `apply_edit`. A PNG copy
is in `docs/architecture.png`.

```mermaid
flowchart LR
    subgraph People["People"]
        User["User at the terminal"]
        Harness["Evaluation harness: auto-approve or scripted SimulatedHuman"]
    end

    subgraph Host["CodeFix host (agent loop)"]
        CLI["CLI: fix, resume, memory, eval, eval-all"]
        Agent["Agent loop: picks next tool, validates arguments, limits steps, cost, time"]
        Gate{"Reproduce-or-ask rule (tested, undone, off by default): failing test seen or human answered?"}
        Approval{"Human approval of the diff"}
        Ask{"Human answer to ask_human"}
        Baseline["Baseline: one model call, no tools"]
    end

    Model["Claude via Anthropic API"]

    subgraph MCP["MCP (stdio)"]
        MCPClient["MCP client"]
        MCPServer["MCP server: list_files, read_file, search_code, run_tests, preview_edit, apply_edit"]
    end

    Sandbox["Test sandbox (--sandbox docker): no network, folder read-only, no host files, non-root, 512 MB, 1 CPU, 128 processes"]

    subgraph Store["Saved state and data"]
        State[("state.json")]
        Checkpoint[("checkpoint.json")]
        Journal[("actions.jsonl journal")]
        Trace[("trace.jsonl")]
        Memory[("Reviewer memory per repository")]
        Repo[("Repository copy")]
    end

    subgraph Evaluation["Evaluation"]
        Hidden[("Hidden tests, pristine case files")]
        Eval["Graders: pass at k, pass hat k, cost, time; baseline vs v1 vs final"]
        Results[("results folder")]
    end

    User -->|"repo and issue"| CLI
    CLI -->|"status, summary, patch.diff"| User
    CLI -->|"issue, settings, limits"| Agent
    Agent <-->|"messages and tool results / reply with tool calls"| Model
    Agent -->|"read-only tool calls"| MCPClient
    MCPClient <-->|"JSON-RPC call / result or error"| MCPServer
    MCPServer <-->|"path-checked reads, exact edits"| Repo
    MCPServer -->|"run_tests: pytest in the sandbox"| Sandbox
    Sandbox -->|"reads only the repository copy"| Repo

    Agent -->|"proposed edit"| Gate
    Gate -->|"no: refused, reproduce or ask"| Agent
    Gate -->|"yes: validated diff"| Approval
    User -->|"approve, or deny with reason"| Approval
    Harness -->|"scripted decision"| Approval
    Approval -->|"approved: apply_edit once"| MCPClient
    Approval -->|"denied: reason to model"| Agent
    Approval -->|"denial reason stored"| Memory
    Memory -->|"remembered notes in instructions"| Agent
    CLI -->|"memory show / forget"| Memory
    Agent -->|"one question"| Ask
    User -->|"typed answer"| Ask
    Harness -->|"scripted answer"| Ask
    Ask -->|"answer to model"| Agent

    Agent -->|"progress after each tool call"| State
    Agent <-->|"conversation and pending turn; read by resume"| Checkpoint
    Agent <-->|"decision, started, done; reused on resume"| Journal
    Agent -->|"calls, results, approvals, cost, time"| Trace

    Baseline <-->|"issue and all .py files / JSON edits"| Model
    Baseline -->|"edits through the same approval"| Approval

    Trace -->|"approval order, repeats, cost, time"| Eval
    Repo -->|"patched files"| Eval
    Hidden -->|"hidden tests; edits replayed"| Eval
    Eval -->|"visible and hidden tests in the same sandbox"| Sandbox
    Eval -->|"PASS or FAIL, comparison table"| Results

    classDef interface fill:#dbeafe,stroke:#2563eb,color:#172554;
    classDef agent fill:#ede9fe,stroke:#7c3aed,color:#3b0764;
    classDef tool fill:#cffafe,stroke:#0891b2,color:#164e63;
    classDef storage fill:#dcfce7,stroke:#16a34a,color:#14532d;
    classDef approval fill:#fef3c7,stroke:#d97706,color:#78350f;
    classDef evaluation fill:#fce7f3,stroke:#db2777,color:#831843;
    class User,CLI,Harness interface;
    class Agent,Model,Baseline agent;
    class MCPClient,MCPServer,Sandbox tool;
    class State,Trace,Repo,Hidden,Results,Checkpoint,Journal,Memory storage;
    class Approval,Ask,Gate approval;
    class Eval evaluation;
```

## Where each required behavior lives

| Requirement | Where |
|---|---|
| Two or more tools, one via MCP | `src/codefix/mcp_server.py` (six MCP tools); local `finish` and `ask_human` tools in `agent.py` |
| Explicit state | `RunState` in `state.py`, saved to `state.json` after each tool call |
| Argument checks, tool-error handling, limits | `Agent._dispatch`, `Agent._loop`, `Agent._run_calls` in `agent.py` |
| Execution trace with cost and time | `trace.py`, `accounting.py`; written to `trace.jsonl` |
| Human approval before changes | `Agent._mutate` + `approval.py`; mutating = any MCP tool without `read_only_hint` |
| Human answers questions | `Agent._ask_human`; offered only when a human can answer; at most 3 per run |
| **Save progress and resume** | `checkpoint.py` (checkpoint, journal, file fingerprints), `Agent.run(checkpoint=...)`, `runner.resume_run`, `codefix resume` |
| **Memory rule** | `memory.py` (`MemoryStore`), `Agent._build_prompt`, `codefix memory show/forget` |
| **Change chosen from a failed trace** | the reproduce-or-ask gate in `Agent._mutate` (`REPRODUCE_RULE`), tested and undone by the keep-or-undo rule; off by default, on in the `final_rule` evaluation system; see `docs/improvement_plan.md` |
| **Access, prompt injection, remaining risks** | `docs/threat_model.md` |
| Test sandbox | `sandbox.py` (`Sandbox`, `self_check`), used by `Workspace.run_tests` and the grader's `run_pytest`; `codefix sandbox build/check`; `tests/test_sandbox.py` |
| First vs final version on the same cases | `Settings.variant` (`v1` turns the rule and memory off; the evaluation does not resume v1 runs, because the first version could not); `evalrun.system_parts`, `evalrun.NOT_COMPARABLE` |
| Baseline | `baseline.py` |
| Evaluation | `grading.py`, `evalrun.py`, `report.py`, cases in `evals/cases/` |
