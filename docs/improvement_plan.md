# Improvement plan

The final version must use a trace from a failed run to choose **one** change, test it, and keep or undo it
based on results. This file is the plan for doing that; the change chosen from the first real runs is at the bottom.

## Rule for choosing and judging a change

1. Run the baseline and the agent on all 15 development cases (`--split dev`, the default) with k = 3 (`codefix eval`). Save the results folders.
2. Read the traces of failed trials (`python scripts/show_trace.py <trace.jsonl>`) and group the failures by cause.
3. Choose the single most common cause that one small change could address.
4. Make that change on a branch. Re-run the **same** 15 development cases, same k, same model settings, same graders.
5. **Keep** the change if pass^3 does not drop, the overall trial success rate rises, no category gets worse,
   and cost per success does not rise by more than 25 percent. Otherwise **undo** it and report that result;
   the course grades honest interpretation, not improvement.
6. The 5 held-out cases (c16-c20, `--split heldout`) are not run, and their results are not looked at, until the change is frozen. Then run baseline, first version and final version on them with the same graders and trial budget.

## Candidate changes (hypotheses to check against real traces, not conclusions)

| Hypothesis | Change to try | What a trace would show |
|---|---|---|
| The agent guesses a fix for vague issues instead of asking | Add an explicit "reproduce before editing; if no failing test or concrete input exists, ask" step to the system prompt | Unclear and missing-info cases end `fixed` or edit code |
| Edits fail because `old` text does not match exactly | On a failed `apply_edit` return the current lines around the best match | Repeated `'old' text not found` tool errors |
| The agent wastes steps re-reading files | Return the file list with sizes and remind it of what it has already read | Many repeated `read_file` calls, step limit reached |
| The agent applies a fix but never re-runs the tests | Require a passing `run_tests` after the last edit before `finish("fixed")` | `fixed` status with the last `run_tests` before the edit |
| Recovery from a tool failure is poor | Say in the prompt that tool errors are retryable and show the error text | Agent finishes `cannot_fix` right after the injected fault |

## Two failed cases to analyze for the submission

Copy the template in `docs/failure_analysis.md` and complete it with real trace excerpts. Use two different
failure causes if possible.

## Chosen change for the final version (decided from the first real runs)

**Observation (trace evidence):** in c23 (`results/20261102_211645_agent_*`, trial 1, seq 8 to 20) the tests passed, the
report named no failing input, and the agent edited anyway without asking. This is the first hypothesis in the table above.
**Change to test:** add a rule to the system prompt and a check in the loop: if `run_tests` passes and the report gives no
concrete failing input, the first edit must be preceded by `ask_human` (or, with no human available, the run ends `needs_info`).
**Keep rule:** same as above. Re-run the 15 development cases and the `hitl` split with k = 3. Keep the change only if pass^3
does not drop on any category (watch c11-c14, where the issue is vague but tests fail, so no question should be needed),
c23 improves, the combined trial success rate over those two sets rises, and cost per success rises by no more than 25 percent. Otherwise undo it and report that. The held-out cases
stay unrun until the change is frozen.
**Second candidate (cost):** the agent costs $0.0295 per success against $0.0070 for the baseline and takes about 5 steps
where 1 call suffices. Only one change is tested at a time; this one is for later.

## Final version: the change as built, and how it is judged (fixed on Nov 25, before any final run)

**What was built.** A host-enforced rule plus a prompt paragraph (`REPRODUCE_RULE` in `agent.py`): before the first
edit the agent must have evidence of the bug, either a `run_tests` result with failing tests (pytest exit code 1 or 2)
or an answer from the human. An edit proposed without evidence is refused before it reaches the reviewer, and the
model is told to reproduce, ask, or finish with `needs_info`. The host checks only that a question was answered, not
that the answer was useful; an unhelpful answer still has to get past the instruction to the model and the reviewer. This is a mechanical version of the plan above: the host
cannot judge whether an issue "gives a concrete failing input", but it can check whether a failure was observed.
Trade-off accepted: in a repository with no failing test the agent must ask (or stop) even when the report contains
an example.

**Systems compared.** `v1` is the agent with the rule, memory and resume turned off (`Settings.variant = "v1"`);
`final` has all three. Both use the same tools, prompts otherwise, model, limits, cases and graders. Interruption
cases (v1 cannot resume) and the memory case (v1 has no memory) differ by design, so they are reported but **left out
of the keep-or-undo decision** for the rule.

**Infrastructure changes since the first version** (not tuning; apply to both systems): stricter grader (replay of
approved edits, tamper check, timeouts, honest pass^k), per-reply tool-call cap and per-call clock check, test-file
rule, escape-code display, API-key handling, `action` ids in the trace, `path` on approval requests.

**Keep-or-undo rule.** Run `codefix eval-all --split dev` and `codefix eval-all --split hitl` (k = 3). Over those 30
cases, excluding the interruption and memory categories (the "comparable" table that `eval-all` prints; see
`evalrun.NOT_COMPARABLE`), keep the rule only if all of these hold for `final` vs `v1`:
1. pass^3 does not drop;
2. no category's trial success rate drops;
3. c23 passes in at least as many trials;
4. the overall trial success rate does not drop;
5. cost per success rises by no more than 25 percent.
Otherwise undo it (set the default variant's rule off), re-run, and report both results honestly.

**Then freeze.** Only after the decision: `codefix eval-all --split heldout` (baseline, v1 and final on c16-c20 and
c36-c39, which have never been run) with the same k, graders and limits.

**Result:** _to be filled in from the runs (see README Results)._
