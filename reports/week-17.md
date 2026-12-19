## Week 17 Progress Report

## Completed Work

- Added a repository readiness check (`python -m studypilot.readiness`) with 19 tests. It verifies that all required reports exist with their sections, that no placeholder is left, that no API key is in a tracked file and `.env` is ignored, that every commit hash written in a report exists in the repository (this catches hashes that became invalid after the history was rewritten when a key had to be removed), that the work is committed and pushed, and how many commits fall into each semester week. It does not need Node.js.
- Verified the submission from a clean clone: <<FILL: what you did and what you found. For example: cloned the fork into a new folder, followed the README step by step, ran `python -m pytest` and `python -m studypilot.smoke`, and what did not work and how you fixed it>>
- <<FILL: any experiment, fix, or improvement you really made this week, with its result. For example: ran the evaluation scenarios with the planner model and compared the pass rate and token use with the fast model>>
- Finalized the README, the final report, and the test and evaluation results; recorded the final commit hash.
- Rehearsed the demonstration, the unseen test scenarios, and the research paper presentation. <<FILL: what you rehearsed and what you corrected after the rehearsal>>

## Important Commits

- Commit hash: <<FILL: hash>>
- Description: Add repository readiness check
- Link: <<FILL: https://github.com/Yoroto-crypto/css4007-ai-agents-final/commit/HASH>>

- Commit hash: <<FILL: hash>>
- Description: <<FILL: the other commits of this week, for example fixes found in the clean-clone check>>
- Link: <<FILL: link>>

## Current Functionality

- The complete project is submitted at the A level: autonomous multi-step agent, tools selected by the model, state and planning, human approval of the consequential action, protection against untrusted output, execution limits, failure handling, verification, tracing, tests, and the evaluation on the real model.
- The repository can be checked for completeness with one command.

## Problems Encountered

- <<FILL: real problems of this week, for example something that failed in the clean clone>>
- The commit hashes written in earlier reports must stay valid; a rewrite of the history would invalidate them, which the readiness check now detects.

## Solutions

- <<FILL: how the problems were solved>>
- The readiness check compares every hash in the reports with the repository.

## What I Learned

- A project is finished when someone else can set it up and run it from the instructions, not when it runs on the author's computer.
- Submission details (valid hashes, no secrets, no placeholders, everything pushed) can be checked automatically, which is safer than checking them by eye.
- Explaining the design and the guardrails clearly is part of the work.

## Next Week

- The project is submitted. Remaining: the defense, with the working demonstration, the unseen test, and the research paper presentation.
