"""Command line interface:  codefix fix | resume | memory | eval | eval-all | validate-cases | sandbox"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from dotenv import dotenv_values, find_dotenv

from .approval import AutoApprover, InteractiveApprover
from .config import Settings
from .progress import ProgressPrinter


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
    return Settings.from_env(model=args.model, max_steps=args.max_steps, max_cost_usd=args.max_cost,
                             variant=getattr(args, "variant", None),
                             reproduce_rule=True if getattr(args, "reproduce_rule", False) else None,
                             sandbox=getattr(args, "sandbox", None))


def _preflight(settings: Settings) -> None:
    """Stop before any API call if the chosen test sandbox cannot run."""
    from .sandbox import Sandbox, SandboxError

    try:
        Sandbox.from_settings(settings).preflight()
    except SandboxError as e:
        sys.exit(f"test sandbox not ready: {e}")


class _listener:
    """Sends each trace event to the terminal display and, with --ui, to the browser review page."""

    def __init__(self, printer, review=None):
        self.printer, self.review = printer, review

    def __call__(self, event):
        self.printer(event)
        if self.review:
            self.review.on_event(event)


def _start_review(args):
    if not getattr(args, "ui", False):
        return None
    import webbrowser
    from .webui import ReviewServer
    review = ReviewServer().start()
    print(f"Review page: {review.url}\n(approve or deny edits and answer questions there; Ctrl+C here still stops the run)")
    if not args.no_browser:
        webbrowser.open(review.url)
    return review


def _end_review(review, state, run_dir) -> None:
    if not review:
        return
    review.finish(state, run_dir)
    print(f"\nThe result is on the review page: {review.url}")
    try:
        input("Press Enter to close the review page. ")
    except (EOFError, KeyboardInterrupt):
        pass
    review.stop()


def cmd_fix(args) -> int:
    from .llm import AnthropicLLM
    from .runner import execute, new_run_id

    _require_key()
    settings = _settings(args)
    _preflight(settings)
    issue = Path(args.issue_file).read_text(encoding="utf-8") if args.issue_file else args.issue
    if not issue:
        sys.exit("provide --issue or --issue-file")
    from .memory import memory_file_for

    run_dir = Path(args.runs_dir) / new_run_id(args.system)
    review = _start_review(args)
    approver = AutoApprover() if args.approve == "auto" else (review or InteractiveApprover())
    llm = AnthropicLLM(settings.model, settings.max_tokens)
    faults = [f for f in (args.faults or "").split(",") if f]
    memory_path = None if args.no_memory or args.system == "baseline" else memory_file_for(Path(args.repo))
    progress = _listener(ProgressPrinter(), review)
    try:
        state = asyncio.run(execute(args.system, issue, Path(args.repo), run_dir, settings, approver, llm, faults,
                                    memory_path=memory_path, on_event=progress))
    except KeyboardInterrupt:
        print(f"\ninterrupted; progress is saved. Continue with:  codefix resume {run_dir}")
        return 130
    progress.printer.summary(state, run_dir)
    _end_review(review, state, run_dir)
    return 0 if state.status in ("fixed", "needs_info") else 1


def cmd_resume(args) -> int:
    from .llm import AnthropicLLM
    from .runner import resume_run

    _require_key()
    import json
    run_dir = Path(args.run_dir)
    cp = json.loads((run_dir / "checkpoint.json").read_text(encoding="utf-8")) if (run_dir / "checkpoint.json").exists() else {}
    settings = Settings(**cp["settings"]) if cp.get("settings") else Settings()
    _preflight(settings)  # a run started in the docker sandbox resumes in it
    review = _start_review(args)
    approver = AutoApprover() if args.approve == "auto" else (review or InteractiveApprover())
    llm = AnthropicLLM(settings.model, settings.max_tokens)
    progress = _listener(ProgressPrinter(), review)
    if review:
        review.set_issue(cp.get("issue", ""))
    try:
        state = asyncio.run(resume_run(run_dir, approver, llm, on_event=progress))
    except (FileNotFoundError, ValueError) as e:
        sys.exit(f"cannot resume: {e}")
    except KeyboardInterrupt:
        print(f"\ninterrupted again; progress is saved. Continue with:  codefix resume {run_dir}")
        return 130
    progress.printer.summary(state, run_dir)
    _end_review(review, state, run_dir)
    return 0 if state.status in ("fixed", "needs_info") else 1


def cmd_memory(args) -> int:
    from .memory import MemoryStore, memory_file_for

    path = memory_file_for(Path(args.repo))
    store = MemoryStore(path)
    if args.action == "show":
        print(f"memory file: {path}")
        notes = store.notes()
        if not notes:
            print("(no remembered reviewer notes for this repository)")
        for n in notes:
            print(f"  [{n['id']}] {n.get('path') or 'any file'}: {n['reason']}   ({n.get('created', '')}, run {n.get('run_id', '')})")
        return 0
    if not args.all and args.id is None:
        sys.exit("forget needs --id N or --all")
    removed = store.forget(note_id=args.id, everything=args.all)
    print(f"removed {removed} note(s) from {path}")
    return 0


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
    _preflight(settings)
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


def cmd_eval_all(args) -> int:
    """One command for the whole comparison: baseline, first version (v1) and final version on the same cases,
    graders, starting conditions and trial budget. Writes a Markdown comparison next to the results folders."""
    import json
    from datetime import datetime

    from .evalrun import SYSTEMS, estimate_cost, run_eval
    from .grading import load_cases
    from .report import comparison_markdown

    settings = _settings(args)
    systems = args.systems.split(",") if args.systems else list(SYSTEMS)
    ids = args.cases.split(",") if args.cases else None
    cases = load_cases(ids=ids, split="all" if ids else args.split)
    total = sum(estimate_cost(s, len(cases), args.trials, settings) for s in systems)
    print(f"{len(cases)} cases x {args.trials} trials x {len(systems)} systems ({', '.join(systems)}), model={settings.model}")
    print(f"worst-case spend (per-run caps): ${total:.2f}")
    if args.estimate:
        return 0
    _require_key()
    _preflight(settings)
    summaries, folders = [], []
    for system in systems:
        print(f"\n--- {system} ---")
        summary, out_dir = asyncio.run(run_eval(system, cases, args.trials, settings, Path(args.out), args.max_total_cost))
        summaries.append(summary)
        folders.append(out_dir)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    md = Path(args.out) / f"{stamp}_comparison_{args.split if not ids else 'selected'}.md"
    md.write_text(
        f"# Comparison ({args.split if not ids else ', '.join(ids)}; k = {args.trials})\n\n"
        + "Results folders: " + ", ".join(f"`{f}`" for f in folders) + "\n\n" + comparison_markdown(summaries),
        encoding="utf-8",
    )
    (md.with_suffix(".json")).write_text(json.dumps({"folders": [str(f) for f in folders]}, indent=2), encoding="utf-8")
    print("\n" + comparison_markdown(summaries))
    print(f"comparison saved to {md}")
    return 0


def cmd_validate(args) -> int:
    from .grading import load_cases, validate_case
    from .sandbox import Sandbox, SandboxError

    sandbox = Sandbox(kind=args.sandbox or os.environ.get("CODEFIX_SANDBOX", "none"))
    try:
        sandbox.preflight()
    except SandboxError as e:
        sys.exit(f"test sandbox not ready: {e}")
    bad = 0
    for case in load_cases():
        problems = validate_case(case, sandbox)
        print(f"{'OK  ' if not problems else 'BAD '} {case.id}")
        for p in problems:
            print(f"       - {p}")
        bad += bool(problems)
    return 1 if bad else 0


def cmd_sandbox(args) -> int:
    """codefix sandbox build: build the test image once.  codefix sandbox check: prove its limits on this machine."""
    import tempfile

    from .sandbox import DEFAULT_IMAGE, Sandbox, SandboxError, self_check

    sandbox = Sandbox(kind="docker", image=args.image or os.environ.get("CODEFIX_SANDBOX_IMAGE", DEFAULT_IMAGE))
    if args.action == "build":
        code = sandbox.build()
        print(f"built {sandbox.image}" if code == 0 else "build failed (is Docker Desktop running?)")
        return code
    try:
        sandbox.preflight()
    except SandboxError as e:
        sys.exit(f"test sandbox not ready: {e}")
    with tempfile.TemporaryDirectory() as tmp:
        ok, out = self_check(sandbox, Path(tmp) / "probe")
    print(out.rstrip())
    print("\nsandbox OK: use --sandbox docker (or CODEFIX_SANDBOX=docker in .env)" if ok else "\nsandbox check FAILED")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    _load_env()
    parser = argparse.ArgumentParser(prog="codefix", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--model", default=None, help="Claude model id (default: CODEFIX_MODEL or claude-sonnet-5-5)")
        p.add_argument("--max-steps", type=int, default=None)
        p.add_argument("--max-cost", type=float, default=None, help="per-run cost cap in USD")
        p.add_argument("--sandbox", choices=["none", "docker"], default=None,
                       help="where test code runs: none = on this machine; docker = locked-down container "
                            "(default: CODEFIX_SANDBOX or none)")

    p_fix = sub.add_parser("fix", help="run the agent on a repository and issue")
    p_fix.add_argument("--repo", required=True, help="repository directory (it is copied, never modified)")
    p_fix.add_argument("--issue", default=None)
    p_fix.add_argument("--issue-file", default=None)
    p_fix.add_argument("--system", choices=["agent", "baseline"], default="agent")
    p_fix.add_argument("--approve", choices=["ask", "auto"], default="ask")
    p_fix.add_argument("--faults", default="", help="e.g. run_tests:error_once (testing only)")
    p_fix.add_argument("--runs-dir", default="runs")
    p_fix.add_argument("--variant", choices=["final", "v1"], default=None, help="agent version (default: final)")
    p_fix.add_argument("--no-memory", action="store_true", help="do not read or update the reviewer memory")
    p_fix.add_argument("--ui", action="store_true",
                       help="review in the browser: diff beside the tests and the agent's reason, approve/deny buttons")
    p_fix.add_argument("--no-browser", action="store_true", help="with --ui: print the page address, do not open it")
    p_fix.add_argument("--reproduce-rule", action="store_true",
                       help="turn on the reproduce-or-ask rule (tested and undone; off by default)")
    common(p_fix)
    p_fix.set_defaults(func=cmd_fix)

    p_res = sub.add_parser("resume", help="continue an interrupted agent run without repeating completed actions")
    p_res.add_argument("run_dir", help="the run folder printed when the run was interrupted, e.g. runs/agent_...")
    p_res.add_argument("--approve", choices=["ask", "auto"], default="ask")
    p_res.add_argument("--ui", action="store_true", help="review in the browser (see codefix fix --ui)")
    p_res.add_argument("--no-browser", action="store_true")
    p_res.set_defaults(func=cmd_resume)

    p_mem = sub.add_parser("memory", help="show or delete the reviewer notes remembered for a repository")
    p_mem.add_argument("action", choices=["show", "forget"])
    p_mem.add_argument("--repo", required=True, help="the repository directory you pass to `codefix fix --repo`")
    p_mem.add_argument("--id", type=int, default=None, help="note id to delete (see `show`)")
    p_mem.add_argument("--all", action="store_true", help="delete every note for this repository")
    p_mem.set_defaults(func=cmd_memory)

    p_eval = sub.add_parser("eval", help="run the evaluation cases for one system")
    p_eval.add_argument("--system", choices=["baseline", "v1", "final", "final_rule", "agent"], required=True,
                        help="baseline = one model call; v1 = first-version agent; final (or agent) = final agent")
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

    p_all = sub.add_parser("eval-all", help="ONE command: baseline, v1 and final on the same cases + comparison table")
    p_all.add_argument("--split", choices=["dev", "heldout", "hitl", "all"], default="dev")
    p_all.add_argument("--cases", default=None, help="comma-separated ids (overrides --split)")
    p_all.add_argument("--systems", default=None, help="subset, e.g. v1,final (default: baseline,v1,final)")
    p_all.add_argument("--trials", type=int, default=3)
    p_all.add_argument("--out", default="results")
    p_all.add_argument("--max-total-cost", type=float, default=None, help="per-system spending stop (USD)")
    p_all.add_argument("--estimate", action="store_true")
    common(p_all)
    p_all.set_defaults(func=cmd_eval_all)

    p_val = sub.add_parser("validate-cases", help="check every case with gold and do-nothing outcomes (no API calls)")
    p_val.add_argument("--sandbox", choices=["none", "docker"], default=None)
    p_val.set_defaults(func=cmd_validate)

    p_sb = sub.add_parser("sandbox", help="build the docker test sandbox, or check its limits on this machine")
    p_sb.add_argument("action", choices=["build", "check"])
    p_sb.add_argument("--image", default=None, help="image name (default: codefix-sandbox:1)")
    p_sb.set_defaults(func=cmd_sandbox)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
