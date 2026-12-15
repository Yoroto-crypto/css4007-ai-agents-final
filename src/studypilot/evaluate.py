"""Run the evaluation scenarios on the real model and write a Markdown report.

    python -m studypilot.evaluate                       # all scenarios, report in reports/
    python -m studypilot.evaluate --repeat 3            # model behaviour varies: measure a pass rate
    python -m studypilot.evaluate --only plan_s001,missing_info
"""

from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path

from .config import AgentConfig
from .dates import is_iso_date
from .errors import ConfigError, LLMError
from .evaluation import default_scenarios, render_report, run_all
from .gemini import GeminiClient


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="studypilot.evaluate")
    parser.add_argument("--only", help="comma-separated scenario names")
    parser.add_argument("--repeat", type=int, default=1, help="runs per scenario (default 1)")
    parser.add_argument("--today", default="2026-12-01", metavar="YYYY-MM-DD",
                        help="reference date (default 2026-12-01, before every deadline in the mock data)")
    parser.add_argument("--out", default="reports/evaluation-results.md")
    parser.add_argument("--trace-dir", default="logs/eval")
    parser.add_argument("--role", choices=["fast", "planner"], default="fast")
    args = parser.parse_args(argv)

    if not is_iso_date(args.today):
        print(f"Invalid date {args.today!r}: use YYYY-MM-DD")
        return 1
    if args.repeat < 1:
        print("--repeat must be at least 1")
        return 1
    scenarios = default_scenarios()
    if args.only:
        wanted = [name.strip() for name in args.only.split(",") if name.strip()]
        unknown = sorted(set(wanted) - {s.name for s in scenarios})
        if unknown:
            print(f"Unknown scenario(s): {', '.join(unknown)}. Available: {', '.join(s.name for s in scenarios)}")
            return 1
        scenarios = [s for s in scenarios if s.name in wanted]

    config = AgentConfig.from_env()
    model = config.model_fast if args.role == "fast" else config.model_planner
    try:
        llm = GeminiClient(config, model=model)
    except ConfigError as exc:
        print(f"Configuration problem: {exc}")
        return 1
    print(f"Model: {llm.model} | reference date: {args.today} | {len(scenarios)} scenario(s) x {args.repeat}")
    try:
        records = run_all(scenarios, llm, config, args.today, Path(args.trace_dir), args.repeat, progress=print)
    except LLMError as exc:  # run_scenario records crashes; this is only a safety net
        print(f"Evaluation aborted: {exc}")
        return 1

    meta = {
        "generated": datetime.datetime.now().isoformat(timespec="seconds"), "model": llm.model,
        "fallback": llm.fallback_model, "today": args.today, "repeat": args.repeat,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_report(records, scenarios, meta), encoding="utf-8")
    passed = sum(r.passed for r in records)
    print(f"\n{passed} of {len(records)} runs passed. Report written to {out}; traces in {args.trace_dir}/")
    return 0 if passed == len(records) else 1


if __name__ == "__main__":
    sys.exit(main())
