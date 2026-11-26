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
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from codefix.report import comparison_markdown

    summaries = [json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:]]
    print(comparison_markdown(summaries))


if __name__ == "__main__":
    main()
