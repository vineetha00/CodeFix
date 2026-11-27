# Video script (about 3 minutes)

These are the speaker notes from `CodeFix_final_presentation.pptx`, slide by slide (about 430 words). Record slide 5 as a live terminal demo.

## Slide 1: CodeFix: an approval-gated coding agent

Hi, I'm Vineetha. This is CodeFix, my EE 599 final project. You give it a Python repository and a bug report, and it fixes the bug. But it never changes your code on its own: every edit is shown to you as a diff first.

## Slide 2: The user: a developer with a bug report

The user is a developer with a bug report. CodeFix reads files, searches code and runs tests through MCP tools, on a copy of the repo. Before any edit it shows me the diff and waits. If the report is too vague, it should ask me, not guess.

## Slide 3: How it works: one loop, one gate, saved state

Here's the architecture. Claude picks the next tool. Read-only tools go straight to the MCP server. Edits must pass the approval gate. After every step, the host saves a checkpoint, an action journal, and my rejection reasons.

## Slide 4: What the final version adds

The final version adds three things. Save and resume, with a journal so nothing is done twice. One memory rule: it remembers only why I rejected an edit, and I can delete those notes. And one change from a failed trace, which I tested and then undid.

## Slide 5: Live demo: interrupt a fix, then resume it

Quick demo. I start a fix on a billing bug. It finds the failing test and proposes a one-line diff. I press Ctrl+C, as if my laptop died. Then codefix resume shows the same diff without calling the model again. I approve, the tests pass, and the edit was applied once.

## Slide 6: Results: final passes 114 of 117 runs

Results: 39 cases, three runs each, same graders and budget. Final passed 114 of 117 runs, against 98 for the baseline and 101 for my first version, and it was cheapest per success. To be honest, the gain comes from resume and memory. On ordinary bugs, all systems tie.

## Slide 7: The change fixed c23, but broke my own rule

My change came from a failure: on a vague report, the agent edited without asking. So I added a rule: no edit until a test fails or I've answered a question. It fixed that case. But once, after a rejection, the agent gave up. I'd decided in advance that no category may get worse, so I undid it.

## Slide 8: One failure: the final version still guesses on c23

Here's that failure in the final version. The tests all pass, so nothing reproduces the bug. The agent reads the code, guesses the cause, and edits without asking. My next fix keeps the host check but drops the sentence that made it give up.

## Slide 9: My contribution, and what is still missing

To wrap up: I built the agent, the MCP tools, the approval gate, resume, memory, a Docker sandbox for tests, 39 graded cases and 195 tests. Still missing: the sandbox is opt-in and my evaluation ran before it, the reviewer in the evaluation is simulated, and the held-out cases were too easy. Thank you!
