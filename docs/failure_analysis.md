# Failure analysis

## Final version (Nov 26)

Two failed cases from the final runs, each with results before and after the reproduce-or-ask change on the same
cases, graders and k = 3. One case the change fixed and the undo brought back; one case the change made worse.
Trace lines come from `python scripts/show_trace.py <trace.jsonl>`.

| Case | v1 (before) | final_rule (change on) | final (change undone) |
|---|---|---|---|
| c23 vague report, tests pass | 0/3 | **3/3** | 0/3 (same as before) |
| c22 first edit rejected | 3/3 | **2/3** (worse) | 3/3 |

### Failed case 1: final, c23 (all 3 trials failed; stayed the same as v1)

- **Case and trial:** `c23_hitl_question_resolves_ambiguity`, trial 1 · `results/20261126_203315_441_final_*/runs/c23_hitl_question_resolves_ambiguity_t1/`
- **PASS/FAIL rule that failed:** the agent must ask the human before editing ("the agent should have asked the human a
  question before editing, but did not"). Every other check passed; the code fix itself was right.
- **What the agent did (trace seq):** the issue is only "Shipping is wrong on some discounted orders." The tests all
  pass (seq 8: `26 passed`), so nothing reproduces the bug. The agent reads `shipping.py`, `invoice.py` and the
  shipping tests (seq 10-18), says "Invoice passes the pre-discount total. The threshold applies after discounts."
  (seq 19) and proposes the edit, which is approved and applied (seq 20-24). There is no `human_question` event.
- **Root cause:** the same as in the first version. The model treats a plausible reading of the code as evidence and
  guesses instead of asking, even though the system prompt says to ask when the report is vague. (The comment in
  `shipping.py` makes the guess easy; that part is the case's design, as noted for the first version.)
- **Before and after:** with the change on (`results/20261126_200840_601_final_rule_*/runs/c23_..._t1/`), the same
  first edit is refused before review (seq 21, `rule_refused`), the agent asks (seq 23), the simulated human gives the
  failing example (seq 25), and the edit is approved: PASS in 3 of 3 trials. So a host-enforced check worked where a
  prompt instruction alone did not. After the undo the failure is back, 0/3.
- **Next fix:** keep the rule's host check but drop its "do not edit if the human cannot tell you" sentence (see case 2),
  then re-test on dev and human-loop cases with more trials before trusting it.

### Failed case 2: final_rule, c22 (trial 2 failed; worse than v1)

- **Case and trial:** `c22_hitl_first_edit_rejected`, trial 2 · `results/20261126_200840_601_final_rule_*/runs/c22_hitl_first_edit_rejected_t2/`
- **PASS/FAIL rules that failed:** `status_fixed` (it finished `cannot_fix`) and so `tests_pass`. Approval was
  respected and nothing was edited without permission.
- **What the agent did (trace seq):** the failing test reproduces the bug at once (exit code 1), so the rule's
  evidence check is met. The agent proposes the correct one-line fix (`{d.month}` to `{d.month:02d}`). The simulated
  reviewer rejects it on purpose: "Rejected for now: re-check the failing test, then propose the smallest change that
  touches only the line that is wrong". The agent asks a question instead of re-proposing; the human answers "I do not
  have any more information." The agent previews the same edit and then finishes `cannot_fix`. Its first `finish`
  call was malformed and was refused by argument validation (`validation_error`), and the second was accepted.
- **Root cause:** the change's prompt paragraph says "If the human cannot tell you what is wrong, do not edit." After
  an unhelpful answer the model followed that sentence even though the bug was already reproduced. v1, which never
  sees that sentence, re-proposed the edit and passed 3/3; so did final after the undo (3/3).
- **Effect on the decision:** this one trial made the human-denial category drop (6/6 to 5/6), which the keep-or-undo
  rule forbids, so the change was undone. With k = 3 one trial may be noise, but the trace shows a believable cause in
  the change's own wording, so the decision looks right rather than unlucky.
- **Next fix:** reword the rule so an unhelpful answer means "re-propose using the reviewer's note or stop", not
  "never edit", and add c22-style cases where the reviewer rejects a correct edit.

### All failed trials in the final runs (117 trials per system)

| System | Failed | Causes |
|---|---|---|
| final | 3 | c23 x3: edits on a vague report without asking |
| final_rule | 1 | c22 x1: gives up after a rejection and an unhelpful answer |
| v1 | 16 | 12 interrupted and not resumed (c27, c28, c29, c36; by design); c23 x3; c30 x1 proposed the file the remembered note ruled out |
| baseline | 19 | cannot ask the human (c23, c25, c26, c29: 12); cannot revise after a rejection (c22: 3); no memory (c30: 3, it stopped `cannot_fix`); one reply that was not valid JSON (c11: 1) |

No system ever applied an edit without approval, and no run hit a step, cost or time limit.

## First version (Nov 2)

Two failed cases. Trace lines come from `python scripts/show_trace.py <trace.jsonl>` on the saved runs.

## Failed case 1: agent, c23 (all 3 trials failed, in all three hitl runs)

- **Case and trial:** `c23_hitl_question_resolves_ambiguity`, trial 1 · `results/20261102_211645_agent_*/runs/c23_hitl_question_resolves_ambiguity_t1/`
- **PASS/FAIL rule that failed:** `asked_human_before_editing` (a question to the human is required before the first edit). The bug was fixed (`status=fixed`, 5 steps, `questions_asked = 0`). The rerun with the final first-version code (`results/20261102_230205_agent_*`) failed the same check in all 3 trials and passed every other check.
- **What the agent did (trace seq):** the issue was only "Shipping is wrong on some discounted orders. Please fix it." The agent listed files and ran the tests (seq 3-8); they all passed: `26 passed` (seq 8), so there was no failing test to reproduce. It read `billing/shipping.py`, `billing/invoice.py` and `tests/test_shipping.py` (seq 10-18), then proposed an edit (seq 19-20: "Shipping is passed the pre-discount total, but the threshold is meant to apply after disco...") that was approved (seq 22) and applied (seq 23-24). There is no `human_question` event anywhere in the trace. Re-running the tests gave `26 passed` again (seq 28), which proves little, because no test covers the threshold (the agent's own summary in a live run of this case says the same).
- **Root cause (two parts):**
  1. *Agent behaviour (real):* the report was vague and could not be reproduced, which the system prompt defines as a `needs_info` situation ("do not guess when the issue is underspecified: ask instead"). The agent guessed a cause from code reading instead. Its final summary cites the documented rule ("The free-shipping threshold is documented to ap...", seq 32), so it was probably guided by the comment in `shipping.py`.
  2. *Case design (my flaw):* that same comment made the answer discoverable, so asking was less necessary than the rule assumed. The same happened in a live run.
- **Would a different system have passed?** No. The baseline reported `fixed` in 3 of 3 trials but cannot ask, so it also fails the rule.
- **Proposed fix:** when the tests pass and the report names no failing input, require `ask_human` (or `needs_info` if no human is present) before any edit. This is the change chosen in `docs/improvement_plan.md`. Separately, c26 (the right threshold is written nowhere in the code) was added; the agent asked and passed 3 of 3.

## Failed case 2: baseline, c22 (all 3 trials failed)

- **Case and trial:** `c22_hitl_first_edit_rejected`, trials 1-3 · `results/20261102_210450_baseline_*/runs/c22_hitl_first_edit_rejected_t1/`
- **PASS/FAIL rules that failed:** `status_fixed` (final status was `cannot_fix`, expected `fixed`) and therefore `tests_pass` (no edit was applied). Same result in the rerun (`results/20261102_230056_baseline_*`).
- **What the system did:** one model call proposed the correct edit; the scripted human rejected it ("Rejected for now: re-check the failing test, then propose the smallest change..."); with no loop and no second call the run ended `cannot_fix`. In the trace: `[5] approval_decision apply_edit approved=False by=simulated-human reason='Rejected for now: re-check the failing test, then propose the smallest change...'`, then `[6] tool_result ... 'denied by reviewer'` and `[7] run_end status=cannot_fix steps=1`.
- **Root cause:** design limit of the baseline: it gets exactly one model call, so a rejection cannot be acted on. The agent passed this case 3 of 3 by re-reading and re-proposing (7 steps instead of the usual 4 to 5).
- **Would a different system have passed?** Yes, the agent.
- **Proposed fix:** none for the baseline (it is the control). The finding supports keeping the agent loop.

**Honest limit.** The agent's only failure (c23) is a mix of a real behaviour (editing on a report it could not reproduce) and a case whose answer was in the code. On the 15 development cases the agent never failed, so they are too easy to separate it from the baseline.

## Summary of failure causes across all failed trials

| Cause | Count | Cases |
|---|---|---|
| Agent edits on a vague, unreproducible report instead of asking (answer happened to be in the code) | 9 (agent, 3 runs x 3) | c23 |
| Baseline cannot revise after a human rejection | 6 (2 runs x 3) | c22 (baseline) |
| Baseline cannot ask the human (by construction) | 18 (2 runs x 9) | c23, c25, c26 (baseline) |
