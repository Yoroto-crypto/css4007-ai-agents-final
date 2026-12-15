"""Readable view of an execution trace (logs/trace.jsonl).

    python -m studypilot.trace_view logs/trace.jsonl          # the last run
    python -m studypilot.trace_view logs/trace.jsonl --run 1  # the first run in the file
    python -m studypilot.trace_view logs/trace.jsonl --all

Used to put a complete multi-step execution trace into the final report.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _short(value: Any, limit: int = 70) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _args(args: Any) -> str:
    if not isinstance(args, dict):
        return _short(args)
    return ", ".join(f"{k}={_short(v, 24)}" for k, v in args.items())


def describe(event: dict) -> str:
    """One-line description of the interesting parts of an event."""
    kind = event.get("event", "?")
    get = event.get
    if kind == "agent_start":
        return f"goal={_short(get('goal'), 90)}"
    if kind == "llm_request":
        return f"model={get('model')} messages={get('messages')} tools={get('tools')}"
    if kind == "llm_retry":
        return f"retry {get('retry')} in {get('delay_s')}s: {_short(get('error'), 60)}"
    if kind == "llm_fallback":
        return f"primary={get('primary')} -> fallback={get('fallback')}"
    if kind == "llm_response":
        return f"model={get('model')} tokens={get('tokens')} tool_calls={get('tool_calls')}"
    if kind == "llm_decision":
        calls = "; ".join(f"{c['name']}({_args(c.get('args'))})" for c in get("tool_calls") or []) or "(text answer)"
        return f"step={get('step')} {calls}"
    if kind in ("tool_call", "tool_error"):
        return f"{get('tool')}({_args(get('args'))})" + (f" {get('error')}" if kind == "tool_error" else "")
    if kind == "tool_result":
        return f"{get('tool')} ok={get('ok')} " + (f"error={_short(get('error'))}" if not get("ok") else f"items={get('items')}")
    if kind == "tool_rejected":
        return f"{get('tool')} problems={_short(get('problems'), 110)}"
    if kind == "tool_denied":
        return f"{get('tool')}: {_short(get('reason'), 90)}"
    if kind == "state_update":
        return f"courses={get('courses')} course_info={get('course_info')} deadlines={get('deadlines')}"
    if kind in ("plan_created", "plan_expanded"):
        return _short(get("steps") or get("added"), 100)
    if kind == "plan_update":
        return f"{get('key')} -> {get('status')} {_short(get('detail') or '', 50)}".rstrip()
    if kind == "replan":
        return f"{get('step')}: {_short(get('reason'), 50)} => {_short(get('action'), 60)}"
    if kind == "approval_requested":
        return f"{_short(get('summary'), 100)} warnings={len(get('warnings') or [])}"
    if kind in ("approval_granted", "approval_denied"):
        return str(get("tool"))
    if kind == "injection_detected":
        rules = sorted({r for f in get("findings") or [] for r in f.get("rules", [])})
        return f"tool={get('tool')} removed={len(get('findings') or [])} rules={rules}"
    if kind == "verification":
        return f"covered={get('covered')}/{get('total')} missing={_short(get('missing'), 60)}"
    if kind in ("plan_submitted", "plan_saved"):
        return " ".join(f"{k}={_short(v, 50)}" for k, v in event.items() if k not in ("ts", "event"))
    if kind == "ask_user":
        return _short(get("question"), 100)
    if kind == "llm_failure" or kind == "llm_error":
        return _short(get("error"), 110)
    if kind == "agent_stop":
        return (f"status={get('status')} reason={get('reason')} steps={get('steps')} "
                f"tool_calls={get('tool_calls')} tokens={get('tokens')} errors={get('errors')}")
    return " ".join(f"{k}={_short(v, 40)}" for k, v in event.items() if k not in ("ts", "event"))


def format_events(events: list[dict]) -> str:
    if not events:
        return "(no events)"
    start = events[0].get("ts", 0.0)
    lines = []
    for event in events:
        offset = event.get("ts", start) - start
        lines.append(f"+{offset:6.2f}s  {event.get('event', '?'):<19} {describe(event)}")
    return "\n".join(lines)


def split_runs(events: list[dict]) -> list[list[dict]]:
    """A trace file collects several runs; each starts with an agent_start event."""
    runs: list[list[dict]] = []
    for event in events:
        if event.get("event") == "agent_start" or not runs:
            runs.append([])
        runs[-1].append(event)
    return runs


def load_events(path: str | Path) -> list[dict]:
    events = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            events.append(json.loads(line))
    return events


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="studypilot.trace_view")
    parser.add_argument("path", nargs="?", default="logs/trace.jsonl")
    parser.add_argument("--run", type=int, help="show run number N (1 = first)")
    parser.add_argument("--all", action="store_true", help="show every run in the file")
    args = parser.parse_args(argv)
    try:
        runs = split_runs(load_events(args.path))
    except (OSError, ValueError) as exc:
        print(f"Cannot read the trace: {exc}")
        return 1
    if not runs:
        print("The trace file is empty.")
        return 1
    if args.all:
        chosen = list(enumerate(runs, 1))
    elif args.run:
        if not 1 <= args.run <= len(runs):
            print(f"The file has {len(runs)} run(s); --run must be between 1 and {len(runs)}.")
            return 1
        chosen = [(args.run, runs[args.run - 1])]
    else:
        chosen = [(len(runs), runs[-1])]
    for number, events in chosen:
        print(f"=== run {number} of {len(runs)} ===")
        print(format_events(events))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
