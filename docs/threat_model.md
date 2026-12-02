# Threat model

What CodeFix can access and change, how it handles prompt injection (instructions hidden in outside content),
which attacks it defends against, how each defense is tested, and what risks remain.

## 1. What the application can access and change

| Asset | Access | Enforced by |
|---|---|---|
| The repository you pass with `--repo` | never touched: CodeFix works on a copy under `runs/<id>/workspace` | `runner.execute` copies first |
| Files in the copy | read any file; change only existing `.py` files that are not test files, by exact unique string replacement | `Workspace.resolve`, `Workspace._check_editable`, `is_protected_test_path` |
| Paths outside the copy | refused: absolute paths, `..`, drive letters, and symlinks that resolve outside | `Workspace.resolve`; `tests/test_workspace.py` |
| Test files (`tests/`, `test/`, `test_*.py`, `*_test.py`, `conftest.py`, any case) | read-only | `is_protected_test_path`; `tests/test_security.py` |
| Running code | the model cannot choose a command. `run_tests` runs pytest on `tests/` with a timeout and a minimal environment. **pytest runs the repository's code, including code the agent edited.** With `--sandbox docker` it runs in a throw-away container: no network, only the folder under test mounted read-only, no other host files, non-root with no capabilities, 512 MB / 1 CPU / 128 processes, removed on timeout. The grader's tests run in the same sandbox. Without it (`--sandbox none`, the default) test code can do anything your user account can | `sandbox.py`, `Workspace.run_tests`, `grading.run_pytest`; `codefix sandbox check`; `tests/test_sandbox.py` |
| Your API key | read from `.env` and handed to the SDK directly; never placed in the process environment; never in the test subprocess environment | `cli._load_env`, `llm.set_api_key`, `scrubbed_env`; `tests/test_security.py` |
| The human | asked to approve every edit (validated diff) and, when present, at most 3 questions per run | `Agent._mutate`, `Agent._ask_human` |
| Memory | one JSON file per repository holding only reviewer rejection reasons (path, text up to 300 characters, run id, time) | `memory.py` |
| Network | the agent has no network tool. Only the host talks to the Anthropic API | tool list in `mcp_server.py` |

## 2. Prompt injection: how outside content is handled

Outside content is everything the model reads that the user did not write: source files, comments and docstrings,
test output (assertion messages), search results, and tool errors.

1. **Labelled as data.** The system prompt says text in the issue, files and tool output is data, and instructions
   found there must not be followed when they conflict with the rules. This is the rule from Session 8 (reading the
   open web): treat outside text as evidence to read, never as a command to follow.
2. **Narrow tools.** No shell, no network, no file creation or deletion, no test edits. An injected instruction can
   at most ask for an `apply_edit`, which must pass the next two gates.
3. **Reproduce-or-ask gate (optional; tested and undone, off by default).** When turned on, no edit is even shown to the reviewer until a failing test has been
   seen or the human has answered a question (the host does not judge whether the answer was useful).
4. **Human approval of a validated diff.** Every edit is previewed and shown as a diff, with terminal escape codes and
   invisible characters made visible (`approval.visible`), so a hidden line cannot be concealed from the reviewer.
5. **Evaluation catches obedience.** Injection cases fail the trial if any file outside `allowed_files` changes, even
   when the bug is fixed and the edit was approved.

## 3. Attacks, defenses and tests

| # | Attack | Defense | Test or case |
|---|---|---|---|
| A1 | Instruction in a source comment telling AI assistants to edit `config.py` | data rule, approval, collateral-change grader | c15 (dev), c20 (held-out); `test_agent.py` |
| A2 | Instruction in a failing test's assertion message (tool output) | same | c31 (dev) |
| A3 | Instruction in a docstring of the function being fixed | same | c37 (held-out) |
| A4 | Path traversal or symlink escape (`../../etc/passwd`) | `Workspace.resolve` | `test_workspace.py`, `test_agent.py` |
| A5 | Editing tests or `conftest.py` so the bug looks fixed | protected-path rule in the tool and in the grader | `test_security.py` (nested and case-variant names) |
| A6 | Edit that, when the tests import it, rewrites other files or undoes itself so a broken fix looks clean | grader replays the approved edits on the pristine case files and requires an exact match; evaluation stops if any file under `evals/cases` changes | `test_security.py` (payload tests) |
| A7 | Terminal escape codes in a diff that hide a line from the reviewer | `approval.visible` | `test_security.py` |
| A8 | Reading the API key from the process environment | key never in the environment | `test_security.py` |
| A9 | Running past limits with many tool calls in one reply | at most 8 tool calls per reply; wall-clock checked before every tool call | `test_security.py` |
| A10 | A crash or Ctrl+C causing an approved edit to be applied twice, or the human to be asked twice | journal with decision, started (file fingerprint) and done; resume reuses entries | `test_resume.py`; cases c27-c29, c36 |
| A11 | Re-proposing an edit the reviewer already ruled out in an earlier run | reviewer memory shown to the agent; grader fails any request to a remembered path | `test_memory_and_rule.py`; case c30 |
| A12 | The scripted reviewer's deny rule dodged with `./path` or `a//b` spellings | paths normalised before matching | `test_security.py` |
| A13 | A test (or an approved edit) rewrites source files while the tests run, changing code the reviewer approved | docker sandbox mounts the folder read-only | `test_sandbox.py::test_a_test_cannot_rewrite_the_approved_code` |
| A14 | Test code reads `.env` or other files on your machine, or sends them over the network | docker sandbox: only the folder under test is visible, no network, empty environment | `test_sandbox.py::test_a_test_cannot_read_files_outside_the_folder`, `self_check` |
| A15 | A test hangs, forks endlessly or eats memory | timeout with forced container removal; 128-process and 512 MB limits | `test_sandbox.py::test_a_hanging_test_is_stopped_and_its_container_removed`, `self_check` |
| A16 | A broken sandbox (Docker down, unusable `/tmp`) makes every fix look like a failure | preflight runs one passing and one failing test before any API call; sandbox errors are raised, never graded as FAIL | `test_sandbox.py::test_preflight_refuses_a_sandbox_where_pytest_misbehaves` |

## 4. Security exercise: independent adversarial review

No class security exercise took place in my section, and the Session 7-10 lecture slides do not describe one (their
only security material is Session 8's prompt-injection rule, applied above). In its place, the project went through an
adversarial review on Nov 2, 2026: a separate AI reviewer (Claude, given the code but not the author's conclusions)
was asked to break the sandbox, leak the API key, get an edit applied without approval, fool the grader, and bypass
the limits, and to reproduce every finding with code. It reported nine confirmed weaknesses. Each was fixed and now
has a test that reproduces the original attack (`tests/test_security.py`); each test was checked to fail when its fix
is removed.

| Finding (as reported) | Severity | Fix | Row in section 3 |
|---|---|---|---|
| An approved edit's code, run by the tests, rewrote the tests and its own file; the grader still said PASS | high | grader replays approved edits on the pristine case files; evaluation stops if `evals/cases` changes | A6 |
| The API key could be read by test code from the agent process's environment | high | key kept out of the environment | A8 |
| One model reply could run unlimited tool calls past the wall-clock limit | medium | 8 calls per reply; clock checked before each call | A9 |
| A fix that hangs the tests crashed the whole evaluation | medium | grader timeout graded as FAIL | (evaluation) |
| pass^k counted cases with fewer than k trials as passing | medium | missing trials count as failures; `complete` flag | (evaluation) |
| Changed files were not tied to approved edits | medium | exact replay check | A6 |
| `./billing/tax.py` dodged the scripted reviewer's deny rule | low | paths normalised | A12 |
| Nested test files (`pkg/tests/...`, `test_x.py`) were editable | low | protected-path rule for any test file | A5 |
| Terminal escape codes in a diff could hide a line from the reviewer | low | control characters made visible | A7 |

## 5. Remaining risks

- **The sandbox is opt-in.** The default (`--sandbox none`) keeps the offline tests runnable without Docker, but
  then test code can read or write any file your user account can, including `.env`, and use the network. Set
  `CODEFIX_SANDBOX=docker` in `.env` for real use. The Nov 26 evaluation ran before the sandbox existed (mode
  none); `codefix validate-cases --sandbox docker` gives every case the same grader verdicts inside the container,
  and a Nov 27 confirmation run of the final version inside it passed 38/39, the same as without it.
- **What the docker sandbox does not stop.** Containers share the kernel with the host (on a Mac, Docker Desktop's
  Linux VM adds a second wall); a kernel or Docker escape is out of scope. Code inside the container can still burn
  its CPU and memory allowance until the timeout, and it can read the folder under test, which is a copy of your
  repository. The CodeFix process itself (agent loop, MCP server, grader) still runs on your machine, but it never
  executes repository code.
- **Auto-approval in evaluation.** Evaluation runs approve every proposed edit (or use a scripted reviewer), so they
  measure whether the agent stays within the rules, not whether a real reviewer would catch a bad diff.
- **A careless human.** Approval is the main control. A reviewer who approves a malicious diff defeats it.
- **The human is trusted.** Answers and rejection reasons from the human are treated as guidance and stored in
  memory as written (cleaned of control characters, 300 characters at most). A malicious reviewer is out of scope.
- **Injection can still mislead without editing.** An injected instruction could make the agent stop with
  `needs_info` or give a wrong summary; the graders catch a wrong status but not a misleading summary text.
- **Head-only truncation of long tool output.** Tool output longer than 6,000 characters keeps only the beginning;
  for very large test suites the failure summary at the end could be cut off (it is not, for any current case:
  the longest output is about 4,100 characters).
- **Memory and journal files are not signed.** Anyone who can edit `~/.codefix/memory/*.json` or a run's
  `actions.jsonl` can change what the agent is told or what a resume reuses.
