## Week 14 Progress Report

## Completed Work

- Added explicit planning by conditional task decomposition (`planning.py`). The plan is not fixed in advance: when the student's courses are known, it is created and expanded with one required step ("get deadlines") and one optional step ("get information") per course. Each tool result marks its step done or failed, and the progress is shown to the model on every step.
- Added adaptation: when a step fails, the agent records a replan event and continues with the remaining courses. The final result is then reported as partial and names the missing data, and the plan may not contain tasks for a course whose data could not be retrieved.
- Added two control actions handled by the agent loop: `submit_plan` (final plan in the validated structured format) and `ask_user` (stop and ask the user when required information, such as the student ID, is missing). Both are validated like tool calls.
- `submit_plan` is rejected, with all problems listed, while required steps are pending, when the plan is malformed (dates, hours, daily limit, order, task kinds), when it is for another student, and when it uses a course that is not the student's or has no verified data. The model can correct the plan and submit again; repeated failures are limited by `MAX_RETRIES`.
- Defined the stopping conditions: an accepted plan or answer, a question to the user (`needs_info`), a limit (steps, tool calls, retries, tokens), or a model failure. Limit stops show the plan progress and never claim success.
- The CLI asks the user the question when the agent needs more information and continues with the answer.
- Added 34 new tests (174 in total): decomposition from observations, replanning, the submit gate, plan consistency checks, partial results, `ask_user`, safe stops with plan progress, and full-stack tests through the Gemini client with a plan delivered as a function call.
- Ran the agent with the real Gemini model on the S001 request. (Describe the result here: status, steps, tool calls, and whether the plan was accepted at the first submission.)
- Selected the research paper and submitted `reports/paper-selection.md`.

## Important Commits

- Commit hash: 8310e44258567b1ad29a9d549658fe42dd80a69b
- Description: Add plan tracking with conditional decomposition and replanning
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/8310e44258567b1ad29a9d549658fe42dd80a69b

- Commit hash: d637ca03eaad5a0339cf1c513e64e9edfdfb86cc
- Description: Add submit_plan and ask_user actions to the agent loop
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/d637ca03eaad5a0339cf1c513e64e9edfdfb86cc

- Commit hash: c7175e8d9cd96a6473cc8b6b2bcf258bd49e8ca0
- Description: Add planning and agent workflow tests; update docs
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/c7175e8d9cd96a6473cc8b6b2bcf258bd49e8ca0

- Commit hash: 7ae38a042f671868c6010e14a84f6b8479e02a22
- Description: Add research paper selection
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/7ae38a042f671868c6010e14a84f6b8479e02a22

## Current Functionality

- The agent completes a multi-step goal: it looks up the student's courses, decides what to retrieve for each course, adapts when a lookup fails, and delivers a validated structured study plan (or asks the user for missing information).
- Incomplete runs are reported honestly as partial, with the missing data named.
- Results are still reported as `unverified`: the plan is checked for structure and for consistency with the retrieved courses, but not yet for coverage of every retrieved deadline.
- Not yet implemented: the approval gate and a write tool for saving the plan, prompt-injection hardening of tool output, and output verification.

## Problems Encountered

- Deciding when the plan should exist: a fixed plan at the start does not fit requests that need no tools or that fail at the first step.
- A model can try to finish too early or invent data for a course whose lookup failed.
- After an accepted `submit_plan` the failure counter was not reset, because the run ended before the reset.
- Gemini's schema format does not accept all the constraints I need for the plan (patterns, ranges, formats).

## Solutions

- The plan is built from observations: it is created at the first course lookup and expanded for the courses found; requests that need no tools never create a plan.
- The submit gate and the consistency checks run in application code, so the model cannot skip them; the progress text only helps the model.
- Reset the counter when a control action succeeds, and added a test for it.
- The schema sent to Gemini keeps types, required fields, task kinds, and descriptions; the remaining constraints are enforced by my validator, and the model gets the exact error messages.

## What I Learned

- Planning does not have to be a long text written by the model: a small explicit structure that is updated from observations makes decisions inspectable and testable.
- Failures are information for the plan. A good agent adapts, reports what is missing, and does not hide the gap.
- Checks on the model's final output must compare it with the data the agent actually retrieved, otherwise the model can produce a well-formed plan that is not grounded in the data.
- A safe stop needs clear conditions: success, a question to the user, a limit, or a failure.

## Next Week

- Add the approval gate and a write tool that saves the plan only after explicit human approval.
- Harden the handling of untrusted tool output against prompt injection and test it in the full workflow.
- Verify the plan against the retrieved deadlines (is every deadline covered?) and report completed, partial, failed, and unverified results correctly.
- Expand the guardrail tests and the trace.
