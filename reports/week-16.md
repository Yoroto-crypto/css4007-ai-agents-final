## Week 16 Progress Report

## Completed Work

- Found and fixed a design defect by comparing the project timeline with the data: the mock data is dated December 2026, so a demonstration on or after those dates would have nothing to plan. The agent now has a reference date (`--today` or `STUDYPILOT_TODAY`). Tasks in the past are rejected, deadlines that have already passed are not required and are listed as "already passed", and the date rules apply only when a reference date is given.
- Made the invalid-key message accurate: Gemini reports an invalid API key as HTTP 400, which previously produced a misleading hint about the model name.
- Added an evaluation harness for the complete agent on the real model (`python -m studypilot.evaluate`). It runs 10 scenarios: a normal plan, the injection in S002, saving with an approval and with a refusal, missing information, an unknown student, a request that needs no tool, an unauthorized request, a failed tool, and a step limit. Each check inspects what happened (status, stop reason, state, trace, files) instead of the model's wording, and the results are written to a Markdown report. Repeated runs give a pass rate because model behaviour varies.
- Added a readable trace view (`python -m studypilot.trace_view`) for the complete multi-step execution trace.
- Ran the full unit test suite: 258 tests, all passing; saved the output in `reports/test-results.txt`.
- Ran the evaluation scenarios on the real Gemini model. All runs passed; the results are in `reports/evaluation-results.md`.
- Because no scenario failed, no corrective change was needed after the real-model runs. The changes of this week came from reviewing the design against the schedule (the reference date) and from checking the accuracy of an error message (the invalid key).
- Wrote the defense materials: a demo script with answers for unseen tests, a question and answer sheet, and study notes for the research paper presentation.
- Prepared the final README section and wrote the final report.

## Important Commits

- Commit hash: 0dce3a8cd801f4853752b55984af82ac0c0a6836
- Description: Add reference date handling and accurate invalid-key message
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/0dce3a8cd801f4853752b55984af82ac0c0a6836

- Commit hash: bb59d9935a91bb850afb78e9af58bfe030981bb2
- Description: Add scenario evaluation harness and trace viewer
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/bb59d9935a91bb850afb78e9af58bfe030981bb2

- Commit hash: d6c1925b1ee9acf754bd9e861d57d0098825399e
- Description: Add evaluation results, test results, and defense documentation
- Link: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/d6c1925b1ee9acf754bd9e861d57d0098825399e

## Current Functionality

- The complete agent works as specified for the A level: autonomous multi-step tool use, state and planning from observations, adaptation to failures, human approval of the consequential action, protection against untrusted output, execution limits, failure recovery, verification, and a full trace.
- The whole system can be evaluated on the real model with one command, and the results are recorded.
- Known limitations: the output filter is rule-based; verification checks coverage and dates, not whether the study hours are sensible; the data is local mock data; model behaviour varies between runs.

## Problems Encountered

- The mock data would be entirely in the past during the defense.
- Real model behaviour varies between runs, so one successful run does not prove reliability.
- The unit tests cannot show how the real model behaves in the unseen situations that the course describes.
- An invalid API key was reported by the service as a generic bad request, so the first error message was misleading.

## Solutions

- A reference date with clear rules for past deadlines and past tasks, set explicitly for demonstrations.
- Scenarios that can be repeated, with a pass rate per scenario.
- Checks based on state, trace, and files, so that the result does not depend on the model's wording.
- An error message that recognizes the invalid-key case and points to the key.

## What I Learned

- A test suite with a fake model proves the code paths; only runs on the real model show how the whole system behaves.
- Reliability has to be measured by repeated runs, not by one good result.
- Data that depends on the calendar needs an explicit reference date.
- Being able to read a trace and explain each decision is as important as the feature itself.

## Next Week

- Finalize the README, the final report, and the documentation; check the repository from a clean clone.
- Record the final commit hash and submit.
- Rehearse the demonstration, the unseen test, and the research paper presentation.
