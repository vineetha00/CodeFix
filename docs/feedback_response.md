# Response to the instructor's feedback (Dec 2026)

| Feedback | What changed | Where |
|---|---|---|
| "The next thing I would want to know is why that particular change is justified." | Every edit now carries the agent's **justification** (final version): the failing test or the human's answer that shows the bug, where any value comes from (quoted with its file), and why the change fixes it. The reviewer also sees the tests **run on a scratch copy with the edit applied**, before approving. | `agent.py` (`JUSTIFY_ADDENDUM`, `try_edit`), `workspace.py` (`try_edit`), shown in the terminal and on the review page |
| Ask before guessing: tell a threshold written in a code comment apart from one missing everywhere. | New rule in the final prompt: never invent a business rule; a value that is written in the issue, tests, code or comments is used and cited, a value written nowhere must be asked for (or `needs_info`). New case **c40**: the same shipping bug as c26, but the right threshold is in a comment, so PASS requires the fix **without** a question. c26 (value nowhere) still requires a question before the first edit. | `scripts/build_hitl_cases.py`, `evals/cases/c40_*`, `tests/test_review.py` |
| "Please use a GUI ... Put the diff beside the failing and passing test results ... a simple browser review page." | `codefix fix --ui` (and `resume --ui`) opens a local review page: the diff on the left; on the right the agent's reason, the tests before the change (failing) and the tests with the change (passing), each with the full pytest output; Approve / Deny with a reason; questions answered in the same page; a live timeline; the final result and patch. Local only, per-run token, no HTML from the repository is ever rendered. | `webui.py`, `review.html`, README "Review in the browser" |
| Walk through one real-library task, separate from the bundled exercises. | Step-by-step walkthrough of humanize 4.12.3 `naturalsize`: failing input, the 3 failing tests, the one-character change, 289/289 tests and the hidden tests passing; plus a separate table for all six real-library cases. | [real_library_walkthrough.md](real_library_walkthrough.md) |
| How does this compare with asking ChatGPT directly? | Our baseline *is* the copy-everything-into-one-prompt approach (same model). Comparison with numbers, ten concrete benefits, and where a chatbot is still the better tool. | [comparison_with_chatbot.md](comparison_with_chatbot.md) |

**Re-run (Dec 9), final version on all 40 cases, k = 3:** 117/120 trials, pass^3 0.975, no approval violations,
$0.041 per success. c40 3/3 (no question, comment cited), c26 3/3 (asks), every one of the 114 approval requests
carried a reason and a scratch-copy test run. The 3 failures are c23, where the "missing" rule turns out to be written in
a code comment, so the agent cited it instead of asking; see the README for why that is a flaw in c23, not hidden.

Also added after the class demo: a live one-line-per-step terminal display with coloured diffs and a run summary
(`progress.py`).

**What did not change:** the MCP tools the model uses (apart from the new optional `justification` field on
`apply_edit`), the approval gate, memory, resume, the sandbox and the graders. `try_edit` is host-only: the model is
never offered it. The first version (`v1`) keeps its original tool and prompt, so its recorded results still describe
it.
