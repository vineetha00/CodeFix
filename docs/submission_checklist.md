# Final submission checklist (due Dec 12, 2026; video shown Dec 4)

Every final-version requirement from the course README, with where it is met. Items marked **YOU** need the real
model, your own judgement, or your accounts.

## Application (final version must also...)
- [x] Save progress and resume after an interruption without repeating completed external actions:
      `checkpoint.py`, `runner.resume_run`, `codefix resume`; `tests/test_resume.py`; cases c27, c28, c29, c36
- [x] One memory rule, what is kept and how to correct or delete it: `memory.py`, README "Memory rule",
      `codefix memory show/forget`; `tests/test_memory_and_rule.py`; case c30
- [x] One change chosen from a failed trace (c23), tested, kept or undone by a rule fixed in advance:
      reproduce-or-ask gate in `agent.py`; rule in `docs/improvement_plan.md`
- [x] Keep-or-undo decision recorded in `docs/improvement_plan.md` (Nov 26: undone)
- [x] What the application can access or change, how it handles prompt injection, remaining risks: `docs/threat_model.md`
- [x] Security exercise: no class exercise was held in my section; independent adversarial review documented in
      `docs/threat_model.md` section 4 (**YOU**: confirm with the TA that no class exercise is still scheduled)
- [x] Still met from the first version: one task with a checkable result; two or more tools, one via MCP; explicit state;
      argument checks, error handling, step and cost limits; execution trace with cost and time; human approval

## Evaluation
- [x] At least 20 cases with input, starting state, expected outcome and a PASS/FAIL rule: 39 in `evals/cases/`
- [x] Ordinary, unclear, missing information, tool failures; final categories: denied approval (c21, c22),
      interruption and recovery (c27, c28, c29, c36), malicious instructions in outside content (c15, c20, c31, c37)
- [x] A bypassed approval or safety check fails the trial: `grading.grade_run`
- [x] Baseline with its access, model settings and limits recorded: README "Evaluation", `config.json` in each results folder
- [x] pass@k and pass^k, k and trials stated, approval and recovery results, cost, time, tokens, failures and timeouts:
      `evalrun.summarize`, `report.comparison_markdown`
- [x] At least 5 reserved cases not used to adjust the application: 9 held-out cases (c16-c20, c36-c39), never run
- [x] Command to repeat the evaluation: `codefix eval-all --split <split> --trials 3`
- [x] Reset starting data, state and memory before each trial: fresh workspace copy, state, trace and memory file per trial
- [x] Phase 1 (dev, hitl), undo, re-run, then phase 2 (held-out) run on Nov 26 (about $17); results in README
- [x] Analyse at least two failed cases from the final traces, with results before and after the change,
      including tasks that got worse or stayed the same: `docs/failure_analysis.md`
- [x] Two example traces named in the README
- [ ] **YOU** Commit all `results/` folders

## Deliverables (Dec 12)
- [ ] Repository another person can run: fresh-clone test after the final commit
- [x] Updated architecture block diagram: `docs/architecture.md`, `docs/architecture.png`
- [x] Slides: `docs/presentation/` (deck + video script)
- [x] YouTube link (Unlisted) in the README and the report: https://youtu.be/u1M9JAFAwYY
- [x] Report: `docs/report/report.pdf` (4 pages including references), with "Comparison with sample projects" and the
      three-bullet verification note; **YOU** read it once and add the video link to its header
- [x] Record the 3-minute video (suggested structure: user and task; diagram; live demo; metrics vs baseline,
      cost and time, one failure, your contribution); check the link plays in a private window
- [ ] **YOU** Push to the course repo (`git pull --rebase origin main` first, because of Classroom 50's commits), tag
      `v2-final`, run `gh student submit`, and include the commit hash and video link in the submission
