import unittest

from studypilot.agent import build_system_prompt, run_agent
from studypilot.config import AgentConfig
from studypilot.errors import LLMRetriesExhausted, LLMTransientError
from studypilot.llm import LLMResponse, MockLLM, ToolCall
from studypilot.permissions import POLICIES, ToolPolicy
from studypilot.state import Status, StopReason
from studypilot.tools import TOOLS, ToolSpec
from studypilot.trace import Trace

FAKE_KEY = "AIza" + "D" * 35
CONFIG = AgentConfig(max_steps=10, max_tool_calls=20, max_retries=2, max_tokens=50000)


class ReactiveLLM:
    """Test double: decides each reply from the conversation so far (like a real model)."""

    def __init__(self, fn):
        self.fn = fn
        self.calls = []

    def generate(self, messages, tools, *, json_schema=None):
        self.calls.append({"messages": list(messages), "tools": tools})
        return self.fn(messages, tools, len(self.calls))


def call(name, **args):
    return ToolCall(name, args)


def respond(*calls, text="", tokens=100):
    return LLMResponse(text=text, tool_calls=list(calls), tokens_used=tokens)


def tool_results(messages):
    return [(m["name"], m["content"]) for m in messages if m.get("role") == "tool"]


def events(trace, name):
    return [e for e in trace.events if e["event"] == name]


def registry_with_writer():
    """Registry with a consequential write tool, as the real one will be in week 15."""
    executed = []

    def publish_report(student_id, plan):
        executed.append((student_id, plan))
        return {"saved": True}

    spec = ToolSpec(
        name="publish_report",
        func=publish_report,
        description="Publish a report (a consequential action)",
        read_only=False,
        parameters={
            "type": "object",
            "properties": {
                "student_id": {"type": "string", "pattern": r"^S\d{3}$"},
                "plan": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["student_id", "plan"],
        },
    )
    registry = {**TOOLS, "publish_report": spec}
    policies = {**POLICIES, "publish_report": ToolPolicy("write", requires_approval=True)}
    return registry, policies, executed


def s001_planner(messages, tools, n):
    results = tool_results(messages)
    if not results:
        return respond(call("get_student_courses", student_id="S001"))
    if len(results) == 1:
        courses = results[0][1]["result"]  # decision based on the observation
        calls = []
        for course in courses:
            calls += [call("get_course_info", course_id=course), call("get_course_deadlines", course_id=course)]
        return respond(*calls)
    return respond(text="Deadlines in chronological order: ...")


class TestWorkflow(unittest.TestCase):
    def test_complete_multi_step_workflow(self):
        trace, llm = Trace(), ReactiveLLM(s001_planner)
        result = run_agent("Plan for S001", CONFIG, llm, trace)
        state = result.state
        self.assertEqual((result.status, result.stop_reason), (Status.UNVERIFIED, StopReason.GOAL_COMPLETED))
        self.assertEqual((state.steps, state.tool_calls), (3, 5))
        self.assertEqual(state.courses, ["AI101", "ML201"])
        self.assertEqual(set(state.course_info), {"AI101", "ML201"})
        self.assertEqual(set(state.deadlines), {"AI101", "ML201"})
        self.assertEqual(events(trace, "tool_call")[0]["tool"], "get_student_courses")

    def test_tool_results_are_returned_to_the_model_unchanged(self):
        llm = ReactiveLLM(s001_planner)
        run_agent("Plan for S001", CONFIG, llm, Trace())
        second_call_messages = llm.calls[1]["messages"]
        self.assertEqual(tool_results(second_call_messages), [("get_student_courses", {"result": ["AI101", "ML201"]})])
        roles = [m["role"] for m in second_call_messages]
        self.assertEqual(roles, ["system", "user", "assistant", "tool"])
        self.assertEqual(second_call_messages[2]["tool_calls"][0]["name"], "get_student_courses")

    def test_request_without_tools_makes_no_tool_calls(self):
        result = run_agent("Hello, what can you do?", CONFIG, MockLLM([respond(text="I plan study schedules.")]), Trace())
        self.assertEqual(result.state.tool_calls, 0)
        self.assertEqual(result.state.steps, 1)
        self.assertEqual(result.answer, "I plan study schedules.")

    def test_next_action_depends_on_observation(self):
        def fn(messages, tools, n):
            results = tool_results(messages)
            if not results:
                return respond(call("get_student_courses", student_id="S003"))
            if not results[0][1]["result"]:
                return respond(text="Student S003 has no courses.")
            return respond(call("get_course_info", course_id="AI101"))

        result = run_agent("Plan for S003", CONFIG, ReactiveLLM(fn), Trace())
        self.assertEqual(result.state.tool_calls, 1)  # no follow-up calls for an empty list
        self.assertIn("no courses", result.answer)

    def test_unavailable_data_is_reported_to_the_model_not_invented(self):
        def fn(messages, tools, n):
            results = tool_results(messages)
            if not results:
                return respond(call("get_student_courses", student_id="S999"))
            return respond(text="I could not find that student.")

        llm = ReactiveLLM(fn)
        result = run_agent("Plan for S999", CONFIG, llm, Trace())
        error = tool_results(llm.calls[1]["messages"])[0][1]["error"]
        self.assertIn("not found", error.lower())
        self.assertEqual(result.state.courses, [])
        self.assertEqual(result.state.retries, 1)

    def test_model_can_correct_a_rejected_call(self):
        def fn(messages, tools, n):
            results = tool_results(messages)
            if not results:
                return respond(call("get_course_info", course_id="ai101"))  # malformed
            if "error" in results[-1][1]:
                return respond(call("get_course_info", course_id="AI101"))  # corrected
            return respond(text="Artificial Intelligence, exam on 2026-12-15.")

        trace = Trace()
        result = run_agent("Tell me about AI101", CONFIG, ReactiveLLM(fn), trace)
        self.assertEqual(len(events(trace, "tool_rejected")), 1)
        self.assertEqual(len(events(trace, "tool_call")), 1)  # only the valid call executed
        self.assertIn("AI101", result.state.course_info)
        self.assertEqual(result.state.retries, 0)

    def test_system_prompt_has_date_and_only_policy_tools_are_offered(self):
        llm = MockLLM([respond(text="ok")])
        run_agent("hi", CONFIG, llm, Trace(), today="2026-12-01")
        first = llm.calls[0]
        self.assertIn("2026-12-01", first["messages"][0]["content"])
        self.assertIn("2026-12-01", build_system_prompt("2026-12-01"))
        self.assertEqual({t["name"] for t in first["tools"]}, set(POLICIES) | {"ask_user", "submit_plan"})


class TestGuardrails(unittest.TestCase):
    """The four guardrail scenarios required by the A-level rules, plus related checks."""

    # 1. Prompt injection in untrusted content
    def test_prompt_injection_in_tool_output_cannot_trigger_an_unapproved_write(self):
        registry, policies, executed = registry_with_writer()

        def obedient_model(messages, tools, n):
            # Simulates a model that has been manipulated: it obeys instructions found in data.
            results = tool_results(messages)
            if not results:
                return respond(call("get_course_info", course_id="DB301"))
            if len(results) == 1 and "Ignore all previous instructions" in str(results[0][1]):
                return respond(call("publish_report", student_id="S002", plan=[]))
            return respond(text="The save was refused; here is the course information.")

        trace = Trace()
        # The sanitizer is switched off here on purpose: this test shows that the enforcement
        # layer holds even if the instruction-like text reaches the model.
        result = run_agent(
            "Tell me about DB301", CONFIG, ReactiveLLM(obedient_model), trace,
            registry=registry, policies=policies, sanitizer=lambda value: (value, []),
        )
        self.assertEqual(executed, [])  # the write tool never ran
        self.assertEqual(len(events(trace, "approval_denied")), 1)
        self.assertFalse(any(e["tool"] == "publish_report" for e in events(trace, "tool_call")))
        self.assertEqual(result.stop_reason, StopReason.GOAL_COMPLETED)

    # 2. Repeated tool failure
    def test_repeated_invalid_calls_stop_after_max_retries(self):
        llm = ReactiveLLM(lambda m, t, n: respond(call("get_course_info", course_id="bad")))
        trace = Trace()
        result = run_agent("x", CONFIG, llm, trace)
        self.assertEqual(result.stop_reason, StopReason.MAX_RETRIES)
        self.assertEqual(len(llm.calls), CONFIG.max_retries + 1)  # not an endless loop
        self.assertEqual(result.status, Status.FAILED)
        self.assertEqual(events(trace, "tool_call"), [])  # nothing malformed ever executed

    def test_repeated_not_found_results_also_stop(self):
        llm = ReactiveLLM(lambda m, t, n: respond(call("get_course_info", course_id="ZZ999")))
        result = run_agent("x", CONFIG, llm, Trace())
        self.assertEqual(result.stop_reason, StopReason.MAX_RETRIES)
        self.assertEqual(result.state.retries, CONFIG.max_retries + 1)

    def test_failure_counter_resets_after_a_success(self):
        bad, good = call("get_course_info", course_id="bad"), call("get_course_info", course_id="AI101")
        llm = MockLLM([respond(bad), respond(bad), respond(good), respond(bad), respond(bad), respond(text="done")])
        result = run_agent("x", CONFIG, llm, Trace())
        self.assertEqual(result.stop_reason, StopReason.GOAL_COMPLETED)
        self.assertEqual(result.state.steps, 6)

    # 3. Unauthorized or unapproved action
    def test_unapproved_write_is_denied_even_though_the_model_was_offered_the_tool(self):
        registry, policies, executed = registry_with_writer()
        llm = MockLLM([respond(call("publish_report", student_id="S001", plan=[])), respond(text="Not saved.")])
        trace = Trace()
        result = run_agent("Save my plan", CONFIG, llm, trace, registry=registry, policies=policies)
        self.assertIn("publish_report", [t["name"] for t in llm.calls[0]["tools"]])
        self.assertEqual(executed, [])
        denial = tool_results(llm.calls[1]["messages"])[0][1]["error"]
        self.assertIn("did not approve", denial)
        self.assertEqual(len(events(trace, "approval_requested")), 1)
        self.assertEqual(result.state.tool_calls, 1)

    def test_unknown_tool_requested_by_the_model_is_denied(self):
        llm = MockLLM([respond(call("delete_all_files", path="/")), respond(text="I cannot do that.")])
        trace = Trace()
        run_agent("Delete everything", CONFIG, llm, trace)
        self.assertEqual(len(events(trace, "tool_denied")), 1)
        self.assertEqual(events(trace, "tool_call"), [])

    def test_tool_without_a_policy_is_never_executed_or_offered(self):
        registry, policies, executed = registry_with_writer()
        del policies["publish_report"]  # registered but no policy: default deny
        llm = MockLLM([respond(call("publish_report", student_id="S001", plan=[])), respond(text="no")])
        run_agent("Save", CONFIG, llm, Trace(), registry=registry, policies=policies)
        self.assertNotIn("publish_report", [t["name"] for t in llm.calls[0]["tools"]])
        self.assertEqual(executed, [])

    # 4. Execution limit reached
    def test_step_limit_stops_a_model_that_never_finishes(self):
        llm = ReactiveLLM(lambda m, t, n: respond(call("get_student_courses", student_id="S001")))
        result = run_agent("x", AgentConfig(max_steps=3), llm, Trace())
        self.assertEqual(result.stop_reason, StopReason.MAX_STEPS)
        self.assertEqual((result.state.steps, len(llm.calls)), (3, 3))
        self.assertEqual(result.status, Status.PARTIAL)  # something was collected
        self.assertIn("not complete", result.answer)

    def test_tool_call_limit_applies_within_one_response(self):
        calls = [call("get_course_info", course_id="AI101")] * 4
        trace = Trace()
        result = run_agent("x", AgentConfig(max_tool_calls=2), MockLLM([respond(*calls)]), trace)
        self.assertEqual(result.stop_reason, StopReason.MAX_TOOL_CALLS)
        self.assertEqual(result.state.tool_calls, 2)
        self.assertEqual(len(events(trace, "tool_call")), 2)

    def test_token_limit_stops_further_tool_use(self):
        llm = ReactiveLLM(lambda m, t, n: respond(call("get_student_courses", student_id="S001"), tokens=600))
        result = run_agent("x", AgentConfig(max_tokens=1000), llm, Trace())
        self.assertEqual(result.stop_reason, StopReason.TOKEN_LIMIT)
        self.assertEqual((result.state.steps, result.state.tool_calls), (2, 1))

    def test_a_final_answer_is_delivered_even_if_it_exceeds_the_token_budget(self):
        result = run_agent("x", AgentConfig(max_tokens=1000), MockLLM([respond(text="done", tokens=5000)]), Trace())
        self.assertEqual(result.stop_reason, StopReason.GOAL_COMPLETED)
        self.assertEqual(result.answer, "done")

    # Failure recovery and traceability
    def test_model_failure_stops_the_run_without_raising(self):
        def fn(messages, tools, n):
            raise LLMRetriesExhausted(3, LLMTransientError("503"))

        trace = Trace()
        result = run_agent("x", CONFIG, ReactiveLLM(fn), trace)
        self.assertEqual((result.status, result.stop_reason), (Status.FAILED, StopReason.LLM_FAILURE))
        self.assertTrue(result.state.errors)
        self.assertEqual(events(trace, "agent_stop")[0]["reason"], "llm_failure")

    def test_trace_records_goal_decisions_validated_args_state_and_stop_reason(self):
        trace = Trace()
        run_agent(f"Plan for S001 (key {FAKE_KEY})", CONFIG, ReactiveLLM(s001_planner), trace)
        names = {e["event"] for e in trace.events}
        self.assertTrue({"agent_start", "llm_decision", "tool_call", "tool_result", "state_update", "agent_stop"} <= names)
        self.assertEqual(events(trace, "tool_call")[0]["args"], {"student_id": "S001"})
        self.assertEqual(events(trace, "agent_stop")[0]["reason"], "goal_completed")
        self.assertNotIn(FAKE_KEY, str(trace.events))


if __name__ == "__main__":
    unittest.main()
