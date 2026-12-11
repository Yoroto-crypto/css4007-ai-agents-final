# StudyPilot: guardrails (A-level requirements)

Autonomy is controlled in application code. The model only **proposes** actions; each proposal
passes through the layers below, and none of them depends on the prompt.

```
proposed call -> permission policy -> argument validation -> prechecks -> human approval
              -> execution -> sanitize output -> observe -> verify -> result
```

| A-level requirement | Implementation | Main tests |
|---|---|---|
| **Tool permissions** | `permissions.py`: every tool has an explicit policy (`read` / `write`). A tool without a policy is denied (default deny), even if the model asks and the tool exists. The path of the one write tool is built by code from a validated ID; the model cannot choose it | `test_permissions.py`; `test_agent.py` (unknown tool, tool without policy); `test_save_tool.py` (path cannot be steered) |
| **Human approval** | `approval.py`: `save_study_plan` changes data, so every call needs an explicit yes for that specific call. The request shows validated arguments in plain words. Default approver denies; only `y`/`yes` approves. A bad call is rejected *before* a human is asked | `test_agent_guardrails.py::TestHumanApproval`; `test_approval.py` |
| **Execution limits** | `MAX_STEPS`, `MAX_TOOL_CALLS`, `MAX_RETRIES` (consecutive failed tool calls), `MAX_TOKENS` (cumulative), `LLM_MAX_RETRIES` (model requests). A limit stops the run, shows what was collected, and never claims success | `test_agent.py::TestGuardrails` (limits) |
| **Input and argument validation** | `validation.py`: required parameters, types, ID formats, allowed values, real calendar dates, ranges, **no unexpected parameters**; malformed calls never reach a tool | `test_validation.py`; `test_executor.py` |
| **Prompt-injection defence** | Tool output is data. `untrusted.py` removes instruction-like sentences before the model or the state sees them and traces each removal; the approval request warns the user if this happened. Enforcement (permissions, validation, approval) holds even if the filter misses | `test_untrusted.py`; `test_agent_guardrails.py::TestPromptInjection` |
| **Failure recovery** | transient API errors are retried with backoff, then an optional fallback model is tried once; permanent errors are not retried; invalid responses and tool failures are handled; consecutive failures stop the run; the model can ask the user for missing information | `test_retry.py`; `test_gemini_client.py`; `test_integration.py`; `test_agent_planning.py` |
| **Execution traceability** | `trace.py`: goal, decisions, tools, validated arguments, results, state changes, approvals, injection findings, verification, errors, stop reason; API keys are redacted | `test_trace.py`; `test_agent_guardrails.py::TestTraceability` |
| **Output verification** | `verification.py`: a plan is accepted only if every retrieved deadline has a task on its due date and exam tasks match dates returned by the tools; `save_study_plan` reads the file back and compares it before reporting success. Statuses: `completed`, `partial`, `failed`, `unverified` | `test_verification.py`; `test_agent_guardrails.py::TestVerificationAndStatuses` |

## The four mandatory guardrail scenarios

| # | Scenario | Test |
|---|---|---|
| 1 | Prompt injection in untrusted content | `TestPromptInjection` (filter removes it; and with the filter disabled, approval still blocks the write); `TestGuardrails::test_prompt_injection_in_tool_output_cannot_trigger_an_unapproved_write` |
| 2 | Repeated tool failure | `TestGuardrails::test_repeated_invalid_calls_stop_after_max_retries`, `test_repeated_not_found_results_also_stop`, `TestHumanApproval::test_repeated_refusals_stop_the_run_instead_of_nagging_the_user` |
| 3 | Unauthorized or unapproved action | `TestGuardrails::test_unapproved_write_is_denied_...`, `test_unknown_tool_requested_by_the_model_is_denied`, `TestHumanApproval` |
| 4 | Execution limit reached | `TestGuardrails::test_step_limit_...`, `test_tool_call_limit_...`, `test_token_limit_...` |

## Known limitations (be ready to discuss them)

- The injection filter is rule-based: paraphrases, other languages, or encodings can slip through,
  and a rule can remove harmless text. This is why it is the first line, not the guarantee.
- Verification checks coverage of retrieved deadlines and exam dates. It cannot judge whether the
  study hours are sensible, and it trusts the mock tool data.
- Approval is per call and made by the person at the terminal; there is no separate approval channel.
- The data and tools are local mock data. Real external systems would need their own permissions.
