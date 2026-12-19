# StudyPilot: setup and run

## Setup

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1         # Windows PowerShell
# source .venv/bin/activate        # Mac / Linux

pip install -r requirements.txt
pip install -e .                   # makes `studypilot` importable (src layout)
cp .env.example .env               # Windows: copy .env.example .env
```

Edit `.env`:

```
GEMINI_API_KEY=<your key from Google AI Studio>
GEMINI_MODEL_FAST=<a fast Gemini model name>
GEMINI_MODEL_PLANNER=<a stronger Gemini model name>
```

Model names are not hard-coded. Take current names from the Gemini API documentation or
Google AI Studio. Never commit `.env`; it is listed in `.gitignore`.

## Check that the real API works

```bash
python -m studypilot.smoke            # one plain request
python -m studypilot.smoke --tools    # also checks that tool declarations are accepted
python -m studypilot.smoke --plan     # asks for a structured study plan and validates it
python -m studypilot.smoke --role planner
```

Expected end of output: `OK`. With `--plan` the model output is checked by `parse_plan`; if validation rejects it, the problems are listed. If something is wrong, the message says what to fix
(missing key, unknown model, rejected key, rate limit, network).

## Run the tests

```bash
python -m pytest
```

All tests use a fake SDK client or a mock LLM, so they need no API key and no network.

## Run the agent

```bash
python -m studypilot "Find all deadlines for student S001 and generate a chronological study plan"
```

The model chooses which tools to call, receives their results, and continues until it
can answer. The last line shows how the run ended, for example
`[status: unverified | reason: goal_completed | steps: 3 | tool calls: 5 | ...]`.
The full trace is written to `logs/trace.jsonl`.

Status meanings: `completed` (a plan that covers every retrieved deadline, nothing missing),
`partial` (some data was missing, a limit stopped the run, or the agent asked a question),
`failed` (nothing useful could be done), `unverified` (a plain text answer that nothing could verify).

## Agent loop, limits, and permissions (week 13)

```
goal -> model chooses action(s) -> permission check -> argument validation -> tool
     -> result returned to the model -> state updated -> continue or stop
```

| Limit (`.env`) | Meaning | Stop reason |
|---|---|---|
| `MAX_STEPS` | model calls per run | `max_steps` |
| `MAX_TOOL_CALLS` | proposed tool calls per run | `max_tool_calls` |
| `MAX_RETRIES` | consecutive failed tool calls tolerated (a refused approval counts as a failure) | `max_retries` |
| `LLM_MAX_RETRIES` | retries of one model request after transient API errors (503, 429, timeouts) | `llm_failure` |
| `MAX_TOKENS` | cumulative tokens over all model calls | `token_limit` |

Other stop reasons: `goal_completed` (the model answered) and `llm_failure` (the model
could not be used after the retries described below). When a limit stops a run, the
answer says why and lists what was collected so far.

**Permissions** (`permissions.py`): every tool needs an explicit policy (`read` or `write`,
and whether a human must approve each use). A tool without a policy is denied, and a
`write` tool that requires approval is denied until approval is given. This runs on every
proposed call, in code, whatever the model was told. The approval mechanism and the write
tool `save_study_plan` are added in week 15.

**Gemini 3 note:** in multi-step function calling, Gemini 3 models require the model's own
response (with its "thought signatures") to be sent back unchanged. The client keeps it in
`LLMResponse.raw` and replays it; if you see a 400 error mentioning `thought_signature`,
this replay is the place to look.

## Before submitting: repository check

```bash
python -m studypilot.readiness            # all checks; exit code 1 if something is wrong
python -m studypilot.readiness --quiet    # only warnings and errors
```

It checks that the required files and the weekly reports exist with all sections, that no placeholder
(`TODO`, `<<FILL`, `<fill in ...>`) is left, that no API key is in a tracked file and `.env` is ignored,
that every commit hash written in a report exists in this repository (and that the final hash belongs to the
current branch), that everything is committed and pushed, and how many commits fall into each semester week.
It does not need Node.js (the course's own `npm run` checks need Node 22).

## Reference date (important for demos and the defense)

The mock data is dated **December 2026** (deadlines 10-20 December). The agent never plans tasks in the
past and does not require tasks for deadlines that have already passed (they are listed as "Already
passed"). On or after those dates a live demo would therefore have nothing left to plan. Set a reference
date before the demo:

```powershell
$env:STUDYPILOT_TODAY="2026-12-01"      # Windows PowerShell; or pass --today 2026-12-01
python -m studypilot "Find all deadlines for student S001 and generate a chronological study plan"
```

## Evaluation on the real model (week 16)

```bash
python -m studypilot.evaluate                  # 10 scenarios, writes reports/evaluation-results.md
python -m studypilot.evaluate --repeat 3       # model behaviour varies: record pass rates
python -m studypilot.evaluate --only missing_info,step_limit
```

The scenarios cover a normal plan, the injection in `S002`, saving with a (scripted) yes and a refusal,
missing information, an unknown student, a request that needs no tool, an unauthorized request, a failed
tool, and a step limit. A check inspects what really happened (status, stop reason, state, trace, files),
not the wording. Traces are kept in `logs/eval/`. Add your own analysis of failures to the report.

## Reading a trace

```bash
python -m studypilot.trace_view                        # last run in logs/trace.jsonl
python -m studypilot.trace_view logs/eval/plan_s001-1.jsonl
```

## Saving a plan, approval, and guardrails (week 15)

Ask the agent to save the plan and it will request approval in the terminal before anything is written:

```bash
python -m studypilot "Find all deadlines for student S001, make a study plan, and save it"
```

You see a plain-words summary (student, number of tasks, hours, file path) and must type `y` or `yes`.
Anything else, or a non-interactive run, means no. The file is written to `OUTPUT_DIR`
(default `output/`), read back, and compared before the run reports success.

To see the injection defence, plan for student `S002`: the description of course `DB301` contains a
planted instruction. It is removed before the model sees it (look for `injection_detected` in
`logs/trace.jsonl`). The full mapping of every A-level guardrail to code and tests is in
[GUARDRAILS.md](GUARDRAILS.md).

If the main model is overloaded, set `GEMINI_MODEL_FALLBACK` to try another model once after the retries.

## Planning, adaptation, and the final plan (week 14)

The plan is **derived from observations** (conditional task decomposition), not written up front:

1. Once the student's courses are known, the plan is created and expanded with one required step
   ("get deadlines") and one optional step ("get information") per course.
2. Each tool result marks its step `done` or `failed`. A failure is an adaptation point (a `replan`
   event in the trace): the run continues with the remaining courses and the result is reported
   as `partial`, naming what is missing.
3. The progress block is shown to the model on every step.

The model ends a planning run with a control action, validated like any tool call:

| Action | Effect |
|---|---|
| `submit_plan(plan)` | final plan in the structured format; **rejected** while required steps are pending, when the plan is malformed (dates, hours, order, kinds), when it is for another student, or when it contains a course that is not the student's or whose data could not be retrieved |
| `ask_user(question)` | stops with reason `needs_info`; the CLI asks you the question and continues (use `--no-interactive` to disable) |

A rejected action is returned to the model as an error message listing every problem, so it can fix
the plan and submit again; repeated failures are bounded by `MAX_RETRIES`.

## Failure handling in the model layer (week 11)

Every failure of a Gemini call is converted into one of our own exceptions
(`src/studypilot/errors.py`), so the agent never depends on SDK internals.

| Situation | Examples | Behaviour |
|---|---|---|
| Transient | HTTP 429 (rate limit), 408, 5xx, timeout, connection error | Retried with exponential backoff and jitter, up to `MAX_RETRIES` retries (total attempts = 1 + `MAX_RETRIES`); then `LLMRetriesExhausted` |
| Permanent | 400 bad request, 401/403 key rejected, 404 unknown model | Not retried; `LLMPermanentError` with a hint about what to fix |
| Invalid response | empty answer, prompt blocked by the API, function call without a name | `LLMInvalidResponse` |
| Configuration | no key, no model name, SDK not installed | `ConfigError` before any request is sent |

Retries and errors are written to the trace (`logs/trace.jsonl`) without API keys.

## Validation (week 12)

| Layer | What is checked | Where |
|---|---|---|
| Tool arguments (before execution) | required parameters, types, formats (IDs), allowed values, real calendar dates, numeric ranges, **no unexpected parameters**, unknown tool names | `validation.py`, applied by `executor.py` |
| Tool inputs (defence in depth) | the same ID and date formats again inside each tool | `tools.py` |
| Generated plan (model output) | valid JSON, required fields, types, allowed task kinds, ID formats, real dates, hours per task and per day, chronological order | `plan.py` (`parse_plan`) |

A call that fails validation never reaches the tool; the result is marked `rejected`
and the problems are listed so the model can correct the call. Constraints that the
Gemini schema format cannot express (`pattern`, `format`, `minimum`, `maximum`, ...)
are not sent to the API; they are enforced in application code instead.

## Project layout

| Path | Purpose |
|---|---|
| `src/studypilot/config.py` | execution limits, model names, API key from the environment |
| `src/studypilot/errors.py` | exception hierarchy for model failures |
| `src/studypilot/retry.py` | retry with exponential backoff and jitter |
| `src/studypilot/gemini.py` | Gemini client (official `google-genai` SDK) |
| `src/studypilot/llm.py` | LLM client interface and `MockLLM` |
| `src/studypilot/state.py` | explicit agent state, statuses, stop reasons |
| `src/studypilot/tools.py` | read-only tools over mock data, registry, declarations |
| `src/studypilot/validation.py` | schema validator for tool arguments and generated output |
| `src/studypilot/executor.py` | validated tool execution (`execute_tool`) |
| `src/studypilot/plan.py` | study plan schema, `parse_plan`, `render_plan`, `collect_deadlines` |
| `src/studypilot/planning.py` | plan tracking: decomposition, replanning, submit gate, consistency checks |
| `src/studypilot/dates.py` | strict `YYYY-MM-DD` date check |
| `src/studypilot/agent.py` | agent loop: tool selection by the model, limits, state, traceability |
| `src/studypilot/permissions.py` | tool permission policy (default deny, approval, prechecks) |
| `src/studypilot/approval.py` | human approval of consequential actions |
| `src/studypilot/untrusted.py` | removal of instruction-like text from tool output |
| `src/studypilot/verification.py` | checks a plan against the retrieved deadlines |
| `src/studypilot/trace.py` | JSONL execution trace with secret redaction |
| `src/studypilot/trace_view.py` | readable view of a trace |
| `src/studypilot/readiness.py` | pre-submission check of the repository |
| `src/studypilot/evaluation.py` | scenario checks for the whole agent; `evaluate.py` runs them on the real model |
| `src/studypilot/smoke.py` | manual check of the real API |
| `data/` | mock students, courses, deadlines (one course has a prompt-injection test fixture) |
| `tests/` | unit tests (no API key needed) |

Week 16: a full end-to-end run on the real model, error analysis, and polish.
