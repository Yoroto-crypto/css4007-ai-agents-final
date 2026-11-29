"""Command-line entry point: python -m studypilot "<goal>"."""

from __future__ import annotations

import argparse
import sys

from .agent import run_agent
from .config import AgentConfig
from .errors import ConfigError, LLMError
from .gemini import GeminiClient
from .trace import Trace

TRACE_PATH = "logs/trace.jsonl"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="studypilot", description="Academic planning agent")
    parser.add_argument("goal", help="what you want the agent to do")
    args = parser.parse_args(argv)

    config = AgentConfig.from_env()
    trace = Trace(TRACE_PATH)
    try:
        llm = GeminiClient(config, trace=trace)
        result = run_agent(args.goal, config, llm, trace)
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
