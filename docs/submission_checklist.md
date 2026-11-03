# Nov 8 submission checklist

Map of the course's first-version requirements to evidence in this repository. Items marked **YOU** need your
real-model runs or your own judgment and cannot be completed offline.

## Application
- [x] One useful task, input to checkable result: `codefix fix --repo ... --issue ...` writes `patch.diff`
- [x] At least two tools, at least one through MCP: six MCP tools + local `finish` (`mcp_server.py`)
- [x] Explicit state: `state.json`, updated after every tool call (`state.py`)
- [x] Tool-argument checks, tool-error handling, step and cost limits (`agent.py`; tests in `tests/test_agent.py`)
- [x] Execution trace with cost and elapsed time (`trace.jsonl`)
- [x] Human approval before any change (`approval.py`; every edit shows its diff)
- [x] Human in the loop beyond approval: the agent can ask the human a question (`ask_human`), and a rejected edit comes back with the reviewer's note
- [x] Human-loop cases: `evals/cases/c21-c26` (split `hitl`), scripted human in `approval.SimulatedHuman`

## Materials
- [x] One-page plan: `docs/plan.md`
- [x] Architecture block diagram: `docs/architecture.md`
- [x] At least 10 cases with PASS/FAIL rules: `evals/cases/*/case.json`, 15 development cases (rules written before any run) + 5 held-out cases for the final
- [x] Setup and evaluation instructions: `README.md`
- [x] Initial evaluation results and baseline comparison: run on Nov 2
- [x] Four evaluations re-run with the final first-version code (Nov 2); README updated with their numbers
- [ ] **YOU** Commit the `results/` folders (all 12 runs and both `live_human_run_*` folders are now in `~/Downloads/codefix-agent/results`)
- [x] Human-loop cases run (`--split hitl`); numbers are in the README
- [x] Real human loop tried live (c26, answered `$75.00`; and c23); saved as `results/live_human_run_c26/` and `results/live_human_run_c23/`. c23 command: `codefix fix --repo evals/cases/c23_hitl_question_resolves_ambiguity/workspace --issue "Shipping is wrong on some discounted orders. Please fix it."` and answer the agent's question; keep that run folder as evidence
- [x] Analysis of two failed cases: `docs/failure_analysis.md` (uses real trace lines)
- [x] Improvement plan: change chosen in `docs/improvement_plan.md` (**YOU** confirm you agree with it)
- [ ] **YOU** README "Comparison with sample projects" and verification note: read them, and skim mini-SWE-agent
      yourself so the first paragraph is true for you
- [ ] **YOU** Check the syllabus AI-use and data policies and keep the disclosure line in the README accurate
- [x] `pricing.json` matches Anthropic's pricing page for `claude-sonnet-5-5` (checked Nov 2)
- [ ] **YOU** Check `docs/plan.md` fits one page when printed or exported
- [ ] **YOU** Fresh-clone test on another folder or machine
- [ ] **YOU** Make sure the instructor can open the repo (add them if it is private), and that `.env` is not committed
- [ ] **YOU** Push to the course assignment repo (`usc-agentic/...-vineetha00`, already in the README clone URL), then run `gh student submit`
- [ ] **YOU** Git tag, then submit repo URL + exact commit hash through the LMS:
      `git tag v1-first-version && git push --tags && git rev-parse HEAD`
