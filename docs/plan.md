# CodeFix: an approval-gated coding agent for small Python repositories

**EE 599 first-version plan** · Vineetha · due Nov 8, 2026

**Intended user.** A maintainer of a small Python library who receives bug reports and wants a proposed
patch they can review, not a change made behind their back.

**Task and scope.** Given a repository and an issue, the agent investigates the code, proposes the smallest
fix, runs the tests, and applies the edit only after the user approves the diff. If the issue is vague, refers
to something missing, or cannot be reproduced, the agent is instructed to ask a question and change nothing. The agent has to
choose its own actions: which files to read, whether to run tests, what to edit, when to ask, and when to stop.
Out of scope for v1: creating files, network access, refactors across many files (small fixes touching two files are in scope), resuming after a crash, and memory
across runs (these are planned for the final version).

**Tools.** One MCP server (stdio) exposing `list_files`, `read_file`, `search_code`, `run_tests`, `preview_edit`
and `apply_edit`, plus a local `finish` tool. All paths are checked, only existing `.py` files outside `tests/`
can be edited, and tests run in a subprocess with a timeout and no API keys in its environment. `apply_edit` is
the only mutating tool; the host requires human approval for any tool not marked read-only.

**Human in the loop.** Two points where a person steers the agent. (1) *Approval:* every edit is shown as a diff and
applied only after the human says yes; a "no" comes back to the model with the reviewer's reason, and it must revise.
(2) *Questions:* when a human is present the agent gets an `ask_human` tool for ambiguous reports (one specific
question, asked before editing, at most 3 per run); if the human cannot answer, the agent stops with `needs_info`
and changes nothing. Six extra cases (c21-c26, split `hitl`) test this with a scripted human.

**Model.** Claude (`claude-sonnet-5-5`) through the Anthropic API. Limits per run: 20 model calls, $0.50, 300 s.

**Baseline.** One model call, no tools and no loop. It receives the issue and the full text of every Python file
(source and visible tests) and returns edits as JSON. Its edits pass through the same approval gate and the same
workspace rules, so the two systems are graded identically.

**Evaluation.** 26 cases with seeded bugs: 15 development, 6 human-in-the-loop (above) and 5 held-out. Development: 10 easy cases on 4 tiny
projects (5 ordinary, 2 unclear requests, 1 missing information, 2 tool failures: a test-runner crash and a timeout)
plus 5 harder cases on an 11-file package (a misleading issue, a stateful bug, a two-file fix, an ordinary bug and a
prompt-injection case). The 5 held-out cases are not run until the change is frozen. Each case has a PASS/FAIL rule
written before any run. A case passes only if the status is correct, visible and hidden tests pass, protected files are
untouched, and every edit was approved. Metrics: pass@3, pass^3 (3 trials per case from a reset state), approval
violations, tokens, cost, and elapsed time, per system and per category.

**Plan.** Oct 20–27 build the core and cases · Oct 28–Nov 2 real-model runs and baseline · Nov 3–5 analyze two
failed cases and choose one change · Nov 6–8 README, diagram, fresh-clone check, Git tag, LMS submission.
