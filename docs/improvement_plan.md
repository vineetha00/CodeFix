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

**Result (Nov 26): UNDO.** Dev (`results/20261126_185804_comparison_dev.md`) and hitl
(`results/20261126_201225_comparison_hitl.md`), k = 3, `final` with the rule on vs `v1`, comparable cases only
(20 dev + 6 hitl = 26 cases, 78 trials each):

| Check | v1 | final + rule | Holds? |
|---|---|---|---|
| 1. pass^3 (cases passing all 3 trials) | 25/26 | 25/26 | yes |
| 2. no category's trial success drops | human_denial 6/6 | human_denial **5/6** | **no** |
| 3. c23 trials passed | 0/3 | 3/3 | yes |
| 4. overall trial success | 75/78 | 77/78 | yes |
| 5. cost per success | $0.0371 | $0.0402 (+8.5%) | yes |

The rule fixed the case it was built for (c23: the agent now asks before editing on a report it cannot reproduce),
but check 2 fails: in c22 trial 2 the reviewer rejected a correct edit, the agent asked a follow-up question, was
told "I do not have any more information", and finished `cannot_fix` instead of re-proposing a smaller edit. The
v1 agent never asked in c22 and passed 3/3. The rule's prompt paragraph tells the agent not to edit when "the human
cannot tell you what is wrong", which plausibly pushed it to give up after the unhelpful answer, so the drop is not
obviously noise. Because the rule was written before any run, the change is undone rather than the rule bent:
`Settings.reproduce_rule` now defaults to off; the default `final` system keeps resume and memory only, and the
rule is kept as the evaluation system `final_rule` so both results can be reproduced. Next: re-run `final` (rule
off) on dev and hitl, then freeze and run the held-out cases. Re-run result (Nov 26, `final` with the rule off;
`results/20261126_203314_comparison_dev.md`, `results/20261126_203647_comparison_hitl.md`): dev 69/69 trials,
hitl 18/21. The only failures are c23 (0/3, the case the rule fixed, now failing again exactly as in v1), and
human_denial is back to 6/6. Comparable cases: 75/78 trials, the same as v1, at $0.0368 per success (v1: $0.0371). The rule-on
runs are kept as `results/*_final_rule_*` (their summaries say `final`, because they ran before the rule was
switched off). The change is now frozen; held-out cases are run next.

