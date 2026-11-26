# Failure analysis

## Final version

_To be written from the final runs (Dec 1): at least two failed cases from the final traces, with results before and after the
reproduce-or-ask change (v1 vs final on the same cases), including any case that got worse or stayed the same._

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
