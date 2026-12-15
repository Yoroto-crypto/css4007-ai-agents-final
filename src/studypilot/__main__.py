"""Command-line entry point: python -m studypilot "<goal>"."""

from __future__ import annotations

import argparse
import datetime
import os
import sys

from .agent import run_agent
from .approval import ConsoleApprover, DenyAll
from .config import AgentConfig
from .dates import is_iso_date
from .errors import ConfigError, LLMError
from .gemini import GeminiClient
from .state import StopReason
from .trace import Trace

TRACE_PATH = "logs/trace.jsonl"
MAX_CLARIFICATIONS = 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="studypilot", description="Academic planning agent")
    parser.add_argument("goal", help="what you want the agent to do")
    parser.add_argument("--no-interactive", action="store_true", help="do not ask follow-up questions")
    parser.add_argument(
        "--today", metavar="YYYY-MM-DD",
        help="reference date (default: STUDYPILOT_TODAY or the real date); the mock data is dated December 2026",
    )
    args = parser.parse_args(argv)

    today = args.today or os.environ.get("STUDYPILOT_TODAY") or datetime.date.today().isoformat()
    if not is_iso_date(today):
        print(f"Invalid date {today!r}: use YYYY-MM-DD")
        return 1

    config = AgentConfig.from_env()
    trace = Trace(TRACE_PATH)
    goal = args.goal
    interactive = not args.no_interactive and sys.stdin.isatty()
    try:
        llm = GeminiClient(config, trace=trace)
        # Non-interactive runs can never approve a change: the default approver says no.
        approver = ConsoleApprover() if interactive else DenyAll()
        for round_number in range(MAX_CLARIFICATIONS + 1):
            result = run_agent(goal, config, llm, trace, approver=approver, today=today)
            if result.stop_reason is StopReason.NEEDS_INFO and interactive and round_number < MAX_CLARIFICATIONS:
                print(f"\nThe agent needs more information:\n{result.answer}")
                reply = input("> ").strip()
                if reply:
                    goal = f"{goal}\n\nQuestion from the assistant: {result.answer}\nUser's answer: {reply}"
                    continue
            break
    except ConfigError as exc:
        print(f"Configuration problem: {exc}")
        return 1
    except LLMError as exc:
        print(f"The model could not be reached or gave an unusable answer: {exc}")
        return 1

    print(result.answer)
    state = result.state
    print(
        f"\n[status: {result.status.value} | reason: "
        f"{result.stop_reason.value if result.stop_reason else '-'} | steps: {state.steps} | "
        f"tool calls: {state.tool_calls} | tokens: {state.tokens_used} | trace: {TRACE_PATH}]"
    )
    return 0 if result.status.value in ("completed", "unverified", "partial") else 1


if __name__ == "__main__":
    sys.exit(main())
