## Week 15 Progress Report

## Completed Work

- Added the consequential action and the human approval gate. The new tool `save_study_plan` writes one file and is only run after an explicit yes for that specific call (`approval.py`). The request shows the validated arguments in plain words, the default approver denies everything, and only "y" or "yes" approves. A malformed call or a plan that fails the checks is rejected before any person is asked.
- Restricted the write tool: the file path is built by code from a validated student ID (the model cannot choose a path), the file is written atomically, then read back and compared with the plan before success is reported.
- Added prompt-injection defence (`untrusted.py`): tool output is treated as data; instruction-like sentences are removed before the model or the agent state sees them, and each removal is traced. The approval request warns the user if such text was found earlier in the run.
- Verified that enforcement does not depend on the filter: tests disable the filter, let a simulated manipulated model obey the planted instruction, and show that the approval gate still blocks the write.
- Added output verification (`verification.py`): a plan is accepted only if every retrieved deadline has a task on its due date and exam tasks match dates returned by the tools. Results are now reported as completed, partial, failed, or unverified.
- Improved failure recovery after a real 503 error from the API: a separate limit for model retries (`LLM_MAX_RETRIES`, default 4) and an optional fallback model that is tried once after the retries.
- Extended the trace with approval requests and decisions, injection findings, verification results, and the saved file.
- Documented every guardrail and mapped it to code and tests (`docs/GUARDRAILS.md`).
- Added 45 new tests (226 in total), including the four mandatory guardrail scenarios: prompt injection, repeated tool failure, unapproved action, and execution limit reached.
- Ran the agent with the real Gemini model. (Describe here: the plain plan request, a request to save the plan with the approval prompt, and the S002 request that triggers the injection filter. Include statuses and what you saw in the trace.)

## Important Commits

- Commit hash: dcc006f0152f33a8bb8dccf38e13bacc16124396
- Description: Add untrusted-output sanitizer and plan verification
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/dcc006f0152f33a8bb8dccf38e13bacc16124396

- Commit hash: 176252505e2212ee2c109488435e8de8a483e94e
- Description: Add human approval gate and save_study_plan tool
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/176252505e2212ee2c109488435e8de8a483e94e

- Commit hash: 356694cf2ae7220d8043bea32d8df0ab401b717d
- Description: Add LLM retry limit and fallback model
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/356694cf2ae7220d8043bea32d8df0ab401b717d

- Commit hash: b8176a6c0997c30a4c7ba4708a2338e3cf1fb8f5
- Description: Add guardrail tests and documentation
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/b8176a6c0997c30a4c7ba4708a2338e3cf1fb8f5

## Current Functionality

- The agent completes a goal autonomously, adapts to failures, delivers or saves a study plan, and reports completed, partial, failed, or unverified results honestly.
- A consequential action cannot run without explicit approval; unauthorized tools, malformed calls, and injected instructions cannot cause an unauthorized action.
- Execution always ends: a verified result, a question to the user, a limit, or a model failure.
- Known limitations: the injection filter is rule-based; verification checks coverage and dates, not whether study hours are sensible; the data is local mock data.

## Problems Encountered

- A real 503 error from the API showed that three short retries are not enough during a demand spike.
- The same retry limit controlled both model failures and tool failures, which are different problems.
- Deciding where the approval request should come in the sequence of checks: asking a person about a call that is invalid would waste their attention and could mislead them.
- The injection filter can only recognize known patterns, and a rule can remove harmless text.
- Tests that replaced a global function broke unrelated parts of the program.

## Solutions

- Separate `LLM_MAX_RETRIES` with longer waiting, plus an optional fallback model.
- The order is: permission, argument validation, prechecks of the plan, then approval, then execution.
- Treated the filter as the first line of defence only; the guarantee comes from permissions, validation, and approval, and a test checks that these still hold when the filter is switched off.
- Made the filter remove only the offending sentence, and checked on the mock data that only the planted text is flagged.
- Made the test replacement precise, so that it affects only the file being verified.

## What I Learned

- Safe autonomy is a set of independent layers. No single layer, especially a prompt, should be trusted alone.
- Human approval is only useful if the request is accurate, specific to one action, and asked only when the action is valid.
- Verification must compare results with the data the agent really retrieved; a well-formed answer is not necessarily a correct one.
- Reliability work (limits, retries, fallback, safe stops) is as important as the agent logic.

## Next Week

- Run complete end-to-end workflows with the real model and record the results.
- Analyze failures and weak points and improve the implementation.
- Prepare the final README, documentation, and the demo script.
- Prepare the explanation of the research paper for the defense.
