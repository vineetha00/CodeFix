# Comparison (c40; k = 3)

Results folders: `results/20261209_223527_483_baseline_claude-sonnet-5-5`, `results/20261209_223538_635_v1_claude-sonnet-5-5`

| System | Model | Cases x trials | pass@3 | pass^3 | Trial success | Approval violations | Failed trials | Limits / errors | Input / output tokens | Total cost | Cost / success | Mean time | Mean steps |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | claude-sonnet-5-5 | 1 x 3 | 1.00 | 1.00 | 1.00 | 0 | 0 | 0 / 0 | 15,807 / 743 | $0.0390 | $0.0130 | 2.2s | 1.0 |
| v1 | claude-sonnet-5-5 | 1 x 3 | 0.00 | 0.00 | 0.00 | 0 | 3 | 0 / 0 | 60,863 / 2,191 | $0.1436 | n/a | 7.7s | 6.0 |

Comparable cases only (leaves out interruption, memory: the first version cannot resume and has no memory, so it fails those by design). This is the headline used for the keep-or-undo decision.

| System | Cases | pass@3 | pass^3 | Trial success |
|---|---|---|---|---|
| baseline | 1 | 1.00 | 1.00 | 1.00 |
| v1 | 1 | 0.00 | 0.00 | 0.00 |

| Category | baseline | v1 |
|---|---|---|
| human_no_question | 3/3 | 0/3 |

| Case | baseline | v1 |
|---|---|---|
| c40_hitl_threshold_written_in_a_comment | 3/3 | 0/3 |
