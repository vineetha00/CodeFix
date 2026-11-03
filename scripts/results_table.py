"""Turn evaluation summary.json files into Markdown tables for the README and report.

Usage:  python scripts/results_table.py results/<baseline_run>/summary.json results/<agent_run>/summary.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    summaries = [json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:]]
    k = summaries[0]["k"]
    print(f"| System | Model | Cases x trials | pass@{k} | pass^{k} | Trial success | Approval violations "
          f"| Total cost | Cost / success | Mean time | Mean steps |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for s in summaries:
        per_success = f"${s['cost_per_success_usd']:.4f}" if s["cost_per_success_usd"] is not None else "n/a"
        print(f"| {s['system']} | {s['model']} | {s['cases']} x {s['k']} | {s['pass_at_k']:.2f} | {s['pass_hat_k']:.2f} "
              f"| {s['trial_success_rate']:.2f} | {s['approval_violations']} | ${s['total_cost_usd']:.4f} "
              f"| {per_success} | {s['mean_elapsed_s']:.1f}s | {s['mean_steps']:.1f} |")
    cats = sorted({c for s in summaries for c in s["by_category"]})
    print("\n| Category | " + " | ".join(s["system"] for s in summaries) + " |")
    print("|---|" + "---|" * len(summaries))
    for c in cats:
        cells = []
        for s in summaries:
            b = s["by_category"].get(c)
            cells.append(f"{b['passes']}/{b['trials']}" if b else "-")
        print(f"| {c} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
