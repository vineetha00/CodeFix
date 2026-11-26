"""Markdown tables comparing evaluation summaries (used by `codefix eval-all` and scripts/results_table.py)."""
from __future__ import annotations


def comparison_markdown(summaries: list[dict]) -> str:
    if not summaries:
        return ""
    k = summaries[0]["k"]
    out = [
        f"| System | Model | Cases x trials | pass@{k} | pass^{k} | Trial success | Approval violations | Failed trials "
        f"| Limits / errors | Input / output tokens | Total cost | Cost / success | Mean time | Mean steps |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in summaries:
        per_success = f"${s['cost_per_success_usd']:.4f}" if s.get("cost_per_success_usd") is not None else "n/a"
        out.append(
            f"| {s['system']} | {s['model']} | {s['cases']} x {s['k']} | {s['pass_at_k']:.2f} | {s['pass_hat_k']:.2f} "
            f"| {s['trial_success_rate']:.2f} | {s['approval_violations']} | {s.get('failed_trials', '-')} "
            f"| {s.get('timeouts_or_limits', 0)} / {s.get('errors', 0)} "
            f"| {s.get('total_input_tokens', 0):,} / {s.get('total_output_tokens', 0):,} | ${s['total_cost_usd']:.4f} "
            f"| {per_success} | {s['mean_elapsed_s']:.1f}s | {s['mean_steps']:.1f} |"
        )
    if any(not s.get("complete", True) for s in summaries):
        out.append("\nWARNING: at least one system did not complete every trial; unrun trials count as failures.")

    if all("comparable" in s for s in summaries):
        ex = ", ".join(summaries[0]["comparable"]["excluded_categories"])
        out += ["", f"Comparable cases only (leaves out {ex}: the first version cannot resume and has no memory, so it "
                    "fails those by design). This is the headline used for the keep-or-undo decision.", "",
                f"| System | Cases | pass@{k} | pass^{k} | Trial success |", "|---|---|---|---|---|"]
        for s in summaries:
            c = s["comparable"]
            out.append(f"| {s['system']} | {c['cases']} | {c['pass_at_k']:.2f} | {c['pass_hat_k']:.2f} | {c['trial_success_rate']:.2f} |")

    cats = sorted({c for s in summaries for c in s["by_category"]})
    out += ["", "| Category | " + " | ".join(s["system"] for s in summaries) + " |",
            "|---|" + "---|" * len(summaries)]
    for c in cats:
        cells = []
        for s in summaries:
            b = s["by_category"].get(c)
            cells.append(f"{b['passes']}/{b['trials']}" if b else "-")
        out.append(f"| {c} | " + " | ".join(cells) + " |")

    case_ids = sorted({cid for s in summaries for cid in s.get("per_case", {})})
    if case_ids:
        out += ["", "| Case | " + " | ".join(s["system"] for s in summaries) + " |",
                "|---|" + "---|" * len(summaries)]
        for cid in case_ids:
            cells = []
            for s in summaries:
                c = s.get("per_case", {}).get(cid)
                cells.append(f"{c['passes']}/{c['trials']}" if c else "-")
            out.append(f"| {cid} | " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"
