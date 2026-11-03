"""Print a trace.jsonl as one readable line per event (useful for failure analysis).

Usage:  python scripts/show_trace.py results/<run>/runs/c01_..._t1/trace.jsonl
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def describe(e: dict) -> str:
    t = e["type"]
    if t == "model_call":
        names = [c["name"] for c in e["tool_calls"]]
        text = (e.get("text") or "").replace("\n", " ")[:90]
        return (f"in={e['input_tokens']} out={e['output_tokens']} ${e['cost_usd']:.4f} {e['latency_s']}s "
                f"calls={names} {text!r}")
    if t == "tool_call":
        return f"{e['tool']} mutating={e['mutating']} args={e['args'][:120]}"
    if t in ("tool_result", "validation_error"):
        return f"{e['tool']} ok={e['ok']} {str(e['output'])[:140]!r}"
    if t == "approval_request":
        return f"{e['tool']} preview={e['preview'][:100]!r}"
    if t == "approval_decision":
        return f"{e['tool']} approved={e['approved']} by={e['by']} reason={e['reason']!r}"
    if t == "human_question":
        return f"agent asks: {e['question'][:150]!r}"
    if t == "human_answer":
        return f"by={e['by']} answer={e['answer'][:150]!r}"
    if t == "tool_exec":
        return f"{e['tool']} mutating={e['mutating']} approval_seq={e['approval_seq']}"
    if t == "run_end":
        return (f"status={e['status']} steps={e['steps']} cost=${e['cost_usd']:.4f} "
                f"time={e['elapsed_s']}s summary={e['summary'][:120]!r}")
    if t == "run_stopped":
        return f"{e['status']}: {e['reason']}"
    if t == "run_start":
        return f"system={e['system']} model={e['model']} issue={e['issue'][:100]!r}"
    return json.dumps({k: v for k, v in e.items() if k not in ("seq", "t", "ts", "type")})[:160]


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
        if line.strip():
            e = json.loads(line)
            print(f"[{e['seq']:>3} {e['t']:>7.2f}s] {e['type']:<18} {describe(e)}")


if __name__ == "__main__":
    main()
