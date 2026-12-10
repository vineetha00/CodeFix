# CodeFix: an approval-gated coding agent for small Python repositories

**EE 599 final report** · Vineetha Vallish Kumar · USC · December 2026 · Code, results and traces: the course repository
(README) · Video: https://youtu.be/u1M9JAFAwYY

## 1. User, task and scope

**User.** A maintainer of a small Python library who receives bug reports and wants a proposed fix they can review,
not a change made behind their back. **Task.** Given a repository and an issue, CodeFix investigates the code, runs the
tests, proposes the smallest fix as a diff, and applies it only after the human approves. If the report is vague or
cannot be reproduced, it should ask one specific question or stop without changing anything. The model chooses its
own actions (what to read, when to run tests, what to edit, when to ask, when to stop); the host enforces the rules.
**Out of scope:** creating or deleting files, network access for the agent, large refactors, and multi-repository work.

## 2. System design

![CodeFix architecture](report_architecture.png)

**Loop and tools.** The agent loop sends the conversation to Claude (`claude-sonnet-5-5`, Anthropic API), validates
every tool call against its JSON schema, and enforces step (20), cost ($0.50) and wall-clock (300 s) limits per run.
Six tools are served by an MCP server over stdio: `list_files`, `read_file`, `search_code`, `run_tests`,
`preview_edit` and `apply_edit`; `finish` and `ask_human` are local. Paths are resolved inside a copy of the
repository; edits must be exact, unique replacements in existing non-test `.py` files. **Human control.** Every tool
not marked read-only needs approval: the reviewer sees a validated diff (control characters made visible) and
approves or denies with a reason, which goes back to the model. Since the feedback, the final version also shows the
agent's written reason and the tests run on a scratch copy with the edit applied (host-only tool `try_edit`, never
offered to the model), in the terminal or on a local browser review page (`--ui`). The agent may ask at most three
questions per run.

**Save and resume (final).** After every model call and tool result the host atomically rewrites `checkpoint.json`
(conversation, next step, the half-finished turn) and appends to `actions.jsonl`, a write-ahead journal keyed by
step and tool-call id: the approval decision, then `exec_start` with a SHA-256 fingerprint of the target file, then
`exec_done`; answers to questions are journaled too. `codefix resume RUN_DIR` finishes the pending turn without a new
model call, reuses recorded decisions and answers, never re-applies a done edit, and decides a started-but-unfinished
edit from the fingerprint (changed means it was written; unchanged means it is applied once). Limits carry across
segments, so a resumed run cannot exceed its budget.

**Memory rule (final).** CodeFix keeps exactly one kind of memory: the reasons a reviewer gave when rejecting an
edit, per repository (path, reason up to 300 characters, run id, time; at most 20 notes, in
`~/.codefix/memory/`). Nothing else is stored: no code, issue text, answers or model output. The notes are shown to
the agent as "reviewer preferences" at the next run. `codefix memory show` lists them with ids, and
`codefix memory forget --id N` or `--all` deletes them; the file is plain JSON and can be edited by hand.

**Test sandbox (final).** Tests run code the agent edited, so they are the riskiest step. With `--sandbox docker`, the
agent's `run_tests` and the grader's visible and hidden tests run in a throw-away container: no network, only the
folder under test mounted read-only, no other host files and an empty environment, non-root with all capabilities
dropped, 512 MB memory, 1 CPU and 128 processes, and forced removal at the time limit. A preflight runs one passing
and one failing test first, so a broken sandbox stops the run instead of making every fix look wrong. On the
author's Mac, `codefix sandbox check` passed all seven probes.

## 3. Access, prompt injection and remaining risks

The model can read only the repository copy, change only what an approved exact edit allows, and cannot run commands
of its choosing or reach the network. The API key is handed to the SDK directly and never enters any process
environment. File contents, test output and docstrings are treated as data: an injected instruction can at most
make the agent propose an edit, which still needs approval, and four injection cases (instructions in two source
comments, a failing test's assertion message and a docstring) fail the trial if any other file changes. An
independent adversarial review found nine weaknesses (for example, an approved edit that rewrote the tests while
they ran so the grader still said PASS, and the API key being readable by test code); each was fixed and now has a
test that fails when the fix is removed.
**Remaining risks:** the sandbox is opt-in (default `none`, so the offline tests run without Docker) and shares the
host kernel; a careless reviewer who approves a bad diff defeats the main control; memory and journal files are not
signed; tool output longer than 6,000 characters keeps only its beginning (the longest current output is about
4,100). Details and attacks A1 to A16 are in `docs/threat_model.md`.

## 4. Evaluation

**Cases and protocol.** 39 cases (plus c40, added after the feedback), each with a repository, an issue, visible tests and hidden tests the agent never
sees: 23 development, 7 human-in-the-loop and 9 held-out cases. Categories cover ordinary bugs, vague or misleading
reports, missing information, tool failures and timeouts, multi-edit and stateful bugs, prompt injection, denied
approval (the reviewer rejects a first, correct edit), questions only the human can answer, interruption and
recovery (at three points: before an edit, after an edit, after an answer), memory, and seeded bugs in two real
libraries (more-itertools 10.7.0 and humanize 4.12.3). A trial passes only if every grader passes: final status,
visible and hidden tests on the patched files, every edit approved before it ran and replayable from the approvals,
test files untouched, no action repeated, and, where relevant, a question asked, a resume completed, a remembered
rejection respected. Every system ran each case k = 3 times with the same graders, limits and budget. **Systems:**
a one-call baseline that sees every `.py` file and returns JSON edits (through the same approval), the first version
(`v1`), the final version, and `final_rule` (final plus the undone change, Section 5). Held-out cases were run once,
after the change was frozen. All systems used `max_tokens` 4096 with default sampling, the same limits, and a fresh
copy of each repository with empty state and memory per trial; all graders are automatic (no model scores outputs).
Repeat with `codefix eval-all --split {dev,hitl,heldout} --trials 3`.

| System (39 cases × 3) | pass@3 | pass^3 | Runs passed | Approval violations | Fail / error / limit | Tokens in / out | Cost | Cost per success | Mean time |
|---|---|---|---|---|---|---|---|---|---|
| Baseline | 0.85 | 0.82 | 98/117 | 0 | 19 / 1 / 0 | 2.23 M / 33 k | $4.79 | $0.049 | 3.1 s |
| First version (v1) | 0.87 | 0.85 | 101/117 | 0 | 16 / 0 / 0 | 1.63 M / 68 k | $3.94 | $0.039 | 7.8 s |
| **Final** | **0.97** | **0.97** | **114/117** | 0 | 3 / 0 / 0 | 1.69 M / 69 k | $4.06 | **$0.036** | 7.9 s |
| final_rule (undone change on) | 1.00 | 0.97 | 116/117 | 0 | 1 / 0 / 0 | 1.97 M / 69 k | $4.63 | $0.040 | 9.0 s |

By split (runs passed, baseline / v1 / final): development 65 / 62 / 69 of 69, human-in-the-loop 6 / 15 / 18 of 21,
held-out 27 / 24 / 27 of 27. No run hit a step, cost or time limit; the only error was one baseline reply that was not
valid JSON. Total spend for every run in this report was about $19.

**Interpretation.** The final version's gain comes from its new abilities, not from better bug fixing. It resumes
all 12 interruption trials (v1: 0, because it cannot resume) and passes the memory case 3/3 (v1: 2/3; once it proposed
the file the reviewer had ruled out). On comparable cases (interruption and memory left out) v1 and final tie at
99/102. The baseline fails the human loop (6/21): it cannot ask, and it cannot revise after a rejection. The
held-out cases did not separate the systems: on unseen ordinary bugs, a well-prompted single call is as accurate as
the agent, so the held-out set was too easy to measure fixing skill; this is the main weakness of the evaluation.
The agent costs less per success than the baseline because the baseline sends every file in one prompt (about
110,000 tokens, $0.36 per call on the more-itertools cases); on small repositories the baseline is about three
times cheaper. **Sandbox check:** a k = 1 run of the final version on all 39 cases inside the Docker sandbox passed
38/39 (only c23 fails, as in every final run) at the same mean time (7.8 s).

**After the instructor's feedback (Dec 9).** We added a browser review page (`codefix fix --ui`) that puts the diff
beside the tests before the edit and the tests run on a scratch copy with the edit applied, a written reason on every
edit, a rule against inventing business rules, and case c40 (the right value is in a code comment, so no question is
allowed; c26 keeps the value nowhere). The re-run of the final version on all 40 cases passed 117/120 runs (pass^3
0.975, $0.041 per success, no approval violations): c40 3/3, c26 3/3, every one of 114 approval requests carried a
reason and a scratch-copy test run. The three failures are c23, whose "missing" rule turns out to be written in a code
comment, so the agent cited it instead of asking; c23 and c40 now disagree, and the fix is to remove that comment from
c23 rather than to change its grader after the fact.

## 5. The change chosen from a failed trace: tested, then undone

In the first version, case c23 ("Shipping is wrong on some discounted orders.", all tests passing) failed 3/3: the
agent read the code, guessed the cause and edited without asking. The change, chosen from that trace, was a
host-enforced rule: refuse any edit until a failing test has been seen or the human has answered a question, plus a
prompt paragraph explaining it. Before running it, the keep-or-undo rule was written down: keep the change only if,
on development and human-in-the-loop cases excluding interruption and memory, pass^3 does not drop, **no category's
trial success drops**, c23 improves, overall trial success does not drop, and cost per success rises by at most 25%.

| Check (26 cases, 78 trials) | v1 | final + rule | Holds? |
|---|---|---|---|
| pass^3 | 25/26 | 25/26 | yes |
| No category drops | human denial 6/6 | human denial **5/6** | **no** |
| c23 trials passed | 0/3 | 3/3 | yes |
| Overall trial success | 75/78 | 77/78 | yes |
| Cost per success | $0.037 | $0.040 (+8.5%) | yes |

The rule fixed its target, but one human-denial trial failed, so the change was **undone** (the rule is kept as the
evaluation system `final_rule` so both results can be reproduced). Re-running the final version without it gave
dev 69/69 and human-in-the-loop 18/21, with c23 back to 0/3. With the rule on, the overall score is actually higher
(116 vs 114 of 117), and with k = 3 a single trial moves a category, so the strict rule may have undone a useful
change; but the trace below shows a believable cause in the change's own wording, and the rule was not bent after
seeing the results.

**Failure analysis 1: final, c23 (stays failed).** Trace (`results/20261126_203315_441_final_*/runs/c23_*_t1`):
`run_tests` reports 26 passed (seq 8), so nothing reproduces the bug; the agent reads three files (seq 10-18), says
"Invoice passes the pre-discount total" (seq 19) and applies an approved edit (seq 20-24) with no `human_question`
event. The fix itself is right, but the case requires asking first. Root cause: a plausible reading of the code is
treated as evidence, despite the prompt's instruction to ask. Before / after: v1 0/3, with the rule 3/3 (the edit is
refused at seq 21, the agent asks, the human gives the failing example, the edit is approved), after the undo 0/3.

**Failure analysis 2: final_rule, c22 trial 2 (got worse).** The failing test reproduces the bug, so the rule's
evidence check is met. The reviewer deliberately rejects the first, correct one-line fix ("re-check the failing test,
then propose the smallest change"). The agent asks a question, is told "I do not have any more information", and
finishes `cannot_fix` instead of re-proposing. Root cause: the rule's sentence "if the human cannot tell you what is
wrong, do not edit" was followed literally after an unhelpful answer. Before / after: v1 3/3, with the rule 2/3,
after the undo 3/3. **Next fix:** keep the host check but replace that sentence with "re-propose using the
reviewer's note, or stop", add more denial cases, and decide with k ≥ 5.

## 6. Limitations and next steps

Approvals and answers in the evaluation are scripted, so a real reviewer's judgement is not measured; the held-out
cases were too easy, so harder held-out bugs (multi-file, real-library) and more trials per case are needed to
measure fixing skill; the sandbox should become the default once Docker is common for users; and memory notes
could be scoped to files that still exist, so stale notes do not mislead the agent.

## 7. Comparison with sample projects

The sample for this subject is mini-SWE-agent; its GitHub page and usage docs were read, but no code was copied and
it was not run, so this is a design comparison. Its `DefaultAgent` is about 100 lines with a linear message history,
the model's only action is a bash command, and its `mini` command starts in `confirm` mode (the user confirms or
rejects every command), with step and cost limits. CodeFix keeps the confirm idea and the limits but differs in what
is gated and how it is checked: six typed MCP tools with schema validation instead of free-form shell; writes limited
to exact replacements in existing non-test files, and only those gated (reads are free) with a validated diff;
rejection reasons fed back and remembered; a question tool; wall-clock limits that survive resume; a checkpoint and
write-ahead journal for resume without repeated actions (not described for mini-SWE-agent); an optional container
sandbox for tests; and its own 39-case evaluation with hidden tests and safety graders instead of SWE-bench. Other
references: Anthropic's *Building Effective Agents* (simple loops, careful tools), the SWE-bench Verified write-up
(grade against tests the agent never sees) and tau-bench (pass^k for reliability). **Contribution:** all code in
`src/codefix/` (agent loop and gates, resume, memory, MCP server and workspace rules, sandbox, graders and evaluation
harness), the 40 cases and their builders, and 212 offline tests, each safety test checked to fail when its
safeguard is removed.

## 8. Verification note

- **Models used:** `claude-sonnet-5-5` through the Anthropic API for the agent and the baseline (settings and limits
  saved in each results folder's `config.json`); Claude (through Claude Code) helped design, write and test the code
  and documentation. Offline tests use a scripted stand-in model.
- **How tested:** 212 offline tests (7 need Docker) and `codefix validate-cases` with and without the sandbox (all 40
  cases with a gold fix and a do-nothing outcome); real-model evaluation of four systems on the first 39 cases with
  k = 3, a k = 1 confirmation run inside the sandbox, and the Dec 9 re-run of the final version on all 40 (k = 3).
- **Known limitations:** the sandbox is opt-in and the k = 3 evaluation ran without it; approvals and answers are
  scripted; the held-out set did not separate the systems.

## References

1. Anthropic, "Building Effective Agents," 2024. https://www.anthropic.com/engineering/building-effective-agents
2. Anthropic, "Raising the bar on SWE-bench Verified with Claude 3.5 Sonnet," 2024. https://www.anthropic.com/engineering/swe-bench-sonnet
3. S. Yao et al., "τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains," arXiv:2406.12045, 2024.
4. mini-SWE-agent, GitHub repository and usage documentation. https://github.com/SWE-agent/mini-swe-agent
5. Model Context Protocol specification. https://modelcontextprotocol.io
