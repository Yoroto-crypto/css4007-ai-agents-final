<!-- DRAFT. Copy it into reports/final-report.md and align the headings with the template in your fork
     (templates/ and the existing reports/final-report.md). Replace everything in <angle brackets>
     with real values and rewrite the statements in your own words. Do not leave placeholders. -->

# Final Report: StudyPilot (A level)

## Project Summary

StudyPilot is an autonomous academic planning agent built on Google Gemini. From a goal such as
"Find all deadlines for student S001 and generate a chronological study plan" it decides which tools to
call, adapts when data is missing, and delivers a validated and verified study plan. It can save the plan
to a file after explicit user approval.

## Repository and Final Commit

- Repository: <link to your fork>
- Final commit hash: <output of `git rev-parse HEAD`>

## Setup and Execution

See `README.md` and `docs/SETUP.md`. In short: create a virtual environment, `pip install -r requirements.txt`,
`pip install -e .`, copy `.env.example` to `.env` and add the API key and model names, then
`python -m studypilot "<goal>"`. The mock data is dated December 2026, so a reference date is set with
`--today` or `STUDYPILOT_TODAY`.

## Architecture

```
goal -> model chooses action(s) -> permission policy -> argument validation -> prechecks -> human approval
     -> tool -> sanitize output -> observe -> update state and plan -> verify -> result
```

| Component | File | Purpose |
|---|---|---|
| Agent loop | `agent.py` | model-driven tool selection, limits, stopping conditions, results |
| Model client | `gemini.py`, `retry.py`, `errors.py` | Gemini function calling, error classification, retries with backoff, optional fallback model |
| Tools | `tools.py` | three read-only tools over mock data and one write tool (`save_study_plan`) |
| Permissions | `permissions.py` | explicit policy per tool, default deny, approval requirement |
| Validation | `validation.py`, `executor.py` | strict argument validation before any execution |
| Approval | `approval.py` | explicit human approval of the consequential action |
| Untrusted output | `untrusted.py` | removal of instruction-like text from tool results |
| Planning | `planning.py`, `plan.py` | plan built from observations, structured plan format |
| Verification | `verification.py` | plan must cover every retrieved deadline |
| State and trace | `state.py`, `trace.py`, `trace_view.py` | explicit state; JSONL trace without secrets |

## Agent State and Execution Design

- **State** (`AgentState`): goal, plan steps with statuses, student ID, courses, course information,
  deadlines, errors, counters (steps, tool calls, consecutive failures, tokens), approval flag, final plan,
  saved path, verification result, findings from the output filter, stop reason.
- **Tool selection:** the model chooses through function calling; the code contains no fixed sequence.
- **Planning:** the plan is created and expanded from observations (conditional decomposition) and adapts
  when a step fails; the result is then reported as partial.
- **Stopping:** an accepted plan or answer, a question to the user, a limit (`MAX_STEPS`, `MAX_TOOL_CALLS`,
  `MAX_RETRIES`, `MAX_TOKENS`), or a model failure. Each has a named stop reason.
- **Results:** `completed`, `partial`, `failed`, `unverified`.

## Guardrails

Implemented in layers that do not depend on the prompt: tool permissions, argument validation, human
approval, removal of instruction-like text from tool output, limits, and output verification. The mapping of
each requirement to code and tests is in `docs/GUARDRAILS.md`.

## Test Results

- Unit tests: <number> tests, all passing (`python -m pytest -v`; output in `reports/test-results.txt`).
  They run with a fake model and need no API key.
- Four mandatory guardrail scenarios (prompt injection, repeated tool failure, unapproved action,
  execution limit): see the table in `docs/GUARDRAILS.md`.
- Real-model evaluation: <x of y> scenario runs passed (`reports/evaluation-results.md`, produced by
  `python -m studypilot.evaluate`).

## Complete Multi-Step Execution Trace

Output of `python -m studypilot.trace_view` for a real run of the S001 request:

```
<paste the trace here>
```

Explain in a few sentences what the agent decided at each step and why.

## Failures Found and Improvements

| Problem observed | Cause | Change made |
|---|---|---|
| Rate-limit/overload error (HTTP 503) stopped a run | three short retries are not enough during a demand spike | separate `LLM_MAX_RETRIES`, longer backoff, optional fallback model |
| Demo on or after the deadlines would have nothing to plan | the mock data is dated December 2026 | reference date (`--today`); past deadlines are listed, not required |
| <your own finding from the evaluation> | <cause> | <change> |

## Research Paper

SPILLWAY: Separating Target Admission from Sanitization to Defend Tool-Using Agents against Prompt Injection
(arXiv:2611.07222). Selection: `reports/paper-selection.md`. Relation to this project: see the presentation
notes; my design shares the principle of enforcing decisions in code, but I did not implement the paper's method.

## Limitations

- The output filter is rule-based and can miss paraphrased instructions; approval and permissions are the
  actual guarantee.
- Verification checks coverage of retrieved deadlines and exam dates, not whether the study hours are sensible.
- All data and tools are local mock data.

## Statement on the Use of AI Coding Assistants

<Rewrite this so that it is true for you.> I used an AI assistant (Claude, from Anthropic, in its chat
interface) throughout the project. It helped me to plan the architecture, wrote drafts of most of the code,
the tests, and the documentation, and explained concepts and the research paper. I created the repository
fork and the environment, ran the code and the tests on my computer, tested the agent with my own Gemini API
key, reported the results and errors back, made the commits, and reviewed the material. I can explain the
design and the code: <describe what you studied and how you checked your understanding>.
