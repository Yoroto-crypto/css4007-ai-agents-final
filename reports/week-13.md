## Week 13 Progress Report

## Completed Work

- Built the first version of the autonomous agent loop (`agent.py`). The model now decides which tool to call next from the results it has received; there is no fixed sequence of calls in the code. Tool results are returned to the model, and the loop continues until the model gives an answer or a limit stops the run.
- Extended the Gemini client for multi-step function calling: tool-call turns, tool results (several parallel results merged into one turn), and replay of the model's own response content. Gemini 3 models reject function-calling histories without their "thought signatures", so the client keeps the provider content and sends it back unchanged.
- Defined and enforced a tool permission policy (`permissions.py`): every tool has an explicit policy, tools without a policy are denied by default, and write tools that require approval are denied until approval is given. The check runs in application code on every proposed call, before argument validation and execution, and does not depend on the prompt.
- Implemented execution limits (`MAX_STEPS`, `MAX_TOOL_CALLS`, `MAX_RETRIES` for consecutive failed tool calls, cumulative `MAX_TOKENS`) with defined stop reasons. When a limit stops the run, the agent reports why and what was collected so far, and does not claim success.
- The agent state is now updated after each successful observation (courses, course information, deadlines), and the trace records the goal, model decisions, permission denials, validated arguments, tool results, state updates, errors, and the stopping reason.
- Model failures (after the retries from week 11) end the run with the reason `llm_failure` instead of raising an exception.
- Added 37 new tests (140 in total): tool selection from observations, tool results returned to the model, requests without tools, self-correction after a rejected call, the four guardrail scenarios (prompt injection, repeated tool failure, unapproved action, limit reached), model failure, trace contents, and full-stack tests with a fake SDK including a transient 503 error.
- Ran the agent with the real Gemini model on the S001 request. (Describe the result here: number of steps and tool calls, the status, and anything unexpected.)

## Important Commits

- Commit hash: d802ebb88ad7b3ea0d50304ff894e1ca867d5eaa
- Description: Add tool permission policy
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/d802ebb88ad7b3ea0d50304ff894e1ca867d5eaa

- Commit hash: 25140fb9b7aa66e7c2f1287b4a6c8c5448805c50
- Description: Add multi-step function calling to the Gemini client
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/25140fb9b7aa66e7c2f1287b4a6c8c5448805c50

- Commit hash: 606622599c9912d4c85474d099116afb4c0e4126
- Description: Add agent loop with limits, state, and tracing
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/606622599c9912d4c85474d099116afb4c0e4126

- Commit hash: cd188e78795b6ca84870e6364ae1a937f71092d9
- Description: Add agent, permission, and integration tests; update docs
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/cd188e78795b6ca84870e6364ae1a937f71092d9

## Current Functionality

- A complete autonomous workflow works: the model looks up a student's courses, decides which courses to inspect from that result, requests course information and deadlines, and answers.
- Unauthorized or unknown tools cannot run, malformed calls are rejected before execution, and the run stops safely when a limit is reached or tools keep failing.
- Final answers are reported as `unverified`: nothing checks them against the retrieved data yet.
- Not yet implemented: explicit planning and replanning, asking the user for missing information as a distinct stopping state, the approval gate and the write tool, prompt-injection hardening of tool output, and output verification.

## Problems Encountered

- Gemini 3 models require thought signatures to be returned in multi-step function calling, so rebuilding the history from plain text would fail.
- With several tool calls in one model response, all results must be sent back together in one turn.
- Deciding what counts as a failure for the retry limit, and whether "not found" is one.
- The first version of my prompt-injection test used a simulated model that kept obeying the injected text on every step, so the agent denied the same action three times and stopped on the retry limit.

## Solutions

- The model's response content is kept as an opaque object and replayed unchanged; consecutive tool results are merged into a single turn.
- Any call that does not succeed (rejected, denied, error, or not found) counts as a failure; a single success resets the counter, so one missing item does not stop a run but repeated failures do.
- The permission check is separate from the prompt and from the list of tools offered to the model. It is tested with a model that deliberately tries a forbidden action.
- Corrected the test so that the simulated model obeys the injection once; the behaviour of the agent (denial, then the retry limit if the model insists) was already correct and is also covered by its own test.

## What I Learned

- Autonomy needs hard boundaries in code: permissions, limits, and stop conditions must not depend on what the model decides to do.
- A manipulated model can only propose actions; whether they run is decided by the application. This is the core idea of the prompt-injection defence.
- A safe stop is part of the design: a run that stops at a limit must say it is incomplete and show what it has.
- Provider details (such as thought signatures) leak into the architecture, so they should be isolated in one client class.

## Next Week

- Add explicit planning and conditional task decomposition, and replanning when data is missing or a tool fails.
- Add a way to stop and ask the user for missing information.
- Generate the final study plan in the validated structured format and report partial results correctly.
- Submit the research paper selection (`reports/paper-selection.md`) by the end of Week 14.
