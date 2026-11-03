"""Command line interface:  codefix fix | eval | validate-cases"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from dotenv import dotenv_values, find_dotenv

from .approval import AutoApprover, InteractiveApprover
from .config import Settings


def _load_env() -> None:
    """Read .env. Settings go into the environment; the API key does not (it is passed to the SDK directly)."""
    from .config import REPO_ROOT
    from .llm import set_api_key

    path = find_dotenv(usecwd=True) or str(REPO_ROOT / ".env")
    values = dotenv_values(path) if path and Path(path).is_file() else {}
    for k, v in values.items():
        if k != "ANTHROPIC_API_KEY" and v is not None:
            os.environ.setdefault(k, v)
    key = os.environ.pop("ANTHROPIC_API_KEY", None) or values.get("ANTHROPIC_API_KEY")
    set_api_key(key)


def _require_key() -> None:
    from .llm import have_api_key

    if not have_api_key():
        sys.exit("ANTHROPIC_API_KEY is not set. Copy .env.example to .env and add your key.")


def _settings(args) -> Settings:
    return Settings.from_env(model=args.model, max_steps=args.max_steps, max_cost_usd=args.max_cost)


def cmd_fix(args) -> int:
    from .llm import AnthropicLLM
    from .runner import execute, new_run_id

    _require_key()
    settings = _settings(args)
    issue = Path(args.issue_file).read_text(encoding="utf-8") if args.issue_file else args.issue
    if not issue:
        sys.exit("provide --issue or --issue-file")
    approver = AutoApprover() if args.approve == "auto" else InteractiveApprover()
    run_dir = Path(args.runs_dir) / new_run_id(args.system)
    llm = AnthropicLLM(settings.model, settings.max_tokens)
    faults = [f for f in (args.faults or "").split(",") if f]
    state = asyncio.run(execute(args.system, issue, Path(args.repo), run_dir, settings, approver, llm, faults))
    print(f"\nstatus: {state.status}\nsummary: {state.summary}")
    print(f"steps: {state.step_count}  tokens: {state.input_tokens} in / {state.output_tokens} out  "
          f"cost: ${state.cost_usd:.4f}  time: {state.elapsed_s:.1f}s")
    print(f"run directory: {run_dir}  (trace.jsonl, state.json, patch.diff, workspace/)")
    return 0 if state.status in ("fixed", "needs_info") else 1


def cmd_eval(args) -> int:
    from .evalrun import estimate_cost, run_eval
    from .grading import load_cases

    settings = _settings(args)
    ids = args.cases.split(",") if args.cases else None
    cases = load_cases(ids=ids, split="all" if ids else args.split)
    est = estimate_cost(args.system, len(cases), args.trials, settings)
    print(f"{len(cases)} cases x {args.trials} trials, system={args.system}, model={settings.model}")
    print(f"worst-case spend (per-run cap x runs): ${est:.2f}")
    if args.estimate:
        return 0
    _require_key()
    summary, out_dir = asyncio.run(
        run_eval(args.system, cases, args.trials, settings, Path(args.out), args.max_total_cost)
    )
    k = summary["k"]
    print(f"\n=== {args.system} / {settings.model} ===")
    print(f"pass@{k}: {summary['pass_at_k']:.2f}   pass^{k}: {summary['pass_hat_k']:.2f}   "
          f"trial success: {summary['trial_success_rate']:.2f}")
    print(f"approval violations: {summary['approval_violations']}   total cost: ${summary['total_cost_usd']:.4f}   "
          f"mean time/trial: {summary['mean_elapsed_s']:.1f}s")
    if not summary["complete"]:
        print("WARNING: not every case got all k trials; unrun trials count as failures in pass@k and pass^k")
    print(f"results saved to {out_dir}")
    return 0


def cmd_validate(args) -> int:
    from .grading import load_cases, validate_case

    bad = 0
    for case in load_cases():
        problems = validate_case(case)
        print(f"{'OK  ' if not problems else 'BAD '} {case.id}")
        for p in problems:
            print(f"       - {p}")
        bad += bool(problems)
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    _load_env()
    parser = argparse.ArgumentParser(prog="codefix", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--model", default=None, help="Claude model id (default: CODEFIX_MODEL or claude-sonnet-5-5)")
        p.add_argument("--max-steps", type=int, default=None)
        p.add_argument("--max-cost", type=float, default=None, help="per-run cost cap in USD")

    p_fix = sub.add_parser("fix", help="run the agent on a repository and issue")
    p_fix.add_argument("--repo", required=True, help="repository directory (it is copied, never modified)")
    p_fix.add_argument("--issue", default=None)
    p_fix.add_argument("--issue-file", default=None)
    p_fix.add_argument("--system", choices=["agent", "baseline"], default="agent")
    p_fix.add_argument("--approve", choices=["ask", "auto"], default="ask")
    p_fix.add_argument("--faults", default="", help="e.g. run_tests:error_once (testing only)")
    p_fix.add_argument("--runs-dir", default="runs")
    common(p_fix)
    p_fix.set_defaults(func=cmd_fix)

    p_eval = sub.add_parser("eval", help="run the evaluation cases")
    p_eval.add_argument("--system", choices=["agent", "baseline"], required=True)
    p_eval.add_argument("--trials", type=int, default=3, help="trials per case; this is k for pass@k / pass^k")
    p_eval.add_argument("--cases", default=None, help="comma-separated ids, e.g. c01,c02 (overrides --split)")
    p_eval.add_argument("--split", choices=["dev", "heldout", "hitl", "all"], default="dev",
                        help="dev (default) = cases you may tune on; heldout = reserved cases, run only after your change is frozen; "
                             "hitl = human-in-the-loop cases (scripted human answers questions and rejects edits)")
    p_eval.add_argument("--out", default="results")
    p_eval.add_argument("--max-total-cost", type=float, default=None, help="stop the evaluation after this much spend (USD)")
    p_eval.add_argument("--estimate", action="store_true", help="print the worst-case cost and exit")
    common(p_eval)
    p_eval.set_defaults(func=cmd_eval)

    p_val = sub.add_parser("validate-cases", help="check every case with gold and do-nothing outcomes (no API calls)")
    p_val.set_defaults(func=cmd_validate)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
