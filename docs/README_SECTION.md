<!-- Paste this at the top of README.md, above the course instructions, then add a line
     "## Course instructions" before the original text. -->

# StudyPilot: an autonomous academic planning agent

An LLM agent (Google Gemini) that plans a student's studies. Given a goal such as
*"Find all deadlines for student S001 and generate a chronological study plan"*, the model decides which
tools to call, adapts when data is missing, and delivers a validated, verified study plan. It can save the
plan to a file, but only after the user approves.

**Level:** A (advanced). **Author:** *your name*. **Final commit:** *paste `git rev-parse HEAD`*.

## Quick start

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .
copy .env.example .env        # then add GEMINI_API_KEY and model names (never commit .env)
python -m pytest              # unit tests, no API key needed
python -m studypilot.smoke    # checks that the real API works
$env:STUDYPILOT_TODAY="2026-12-01"   # the mock data is dated December 2026
python -m studypilot "Find all deadlines for student S001 and generate a chronological study plan"
```

More: [setup and usage](docs/SETUP.md), [guardrails and their tests](docs/GUARDRAILS.md),
[demo and defense notes](docs/DEMO.md), [proposal](reports/proposal.md),
[final report](reports/final-report.md), [evaluation results](reports/evaluation-results.md).

## What it demonstrates

| Requirement | Where |
|---|---|
| Autonomous multi-step goal, tools chosen by the model | `src/studypilot/agent.py`, `tools.py`, `gemini.py` |
| Explicit state, planning from observations, replanning | `state.py`, `planning.py` |
| Stopping conditions and execution limits | `agent.py`, `.env.example` (`MAX_STEPS`, `MAX_TOOL_CALLS`, `MAX_RETRIES`, `MAX_TOKENS`, `LLM_MAX_RETRIES`) |
| Guardrails: permissions, validation, approval, untrusted output, verification | `permissions.py`, `validation.py`, `approval.py`, `untrusted.py`, `verification.py` |
| Failure handling (retries, fallback model, safe stops) | `retry.py`, `errors.py`, `gemini.py` |
| Execution tracing | `trace.py`, `trace_view.py` (`logs/trace.jsonl`) |
| Tests | `tests/` (unit tests with a fake model) and `python -m studypilot.evaluate` (real model) |

## AI assistance

AI assistants were used to build this project.
