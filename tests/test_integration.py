"""Agent + real GeminiClient + fake SDK: the whole stack without network access."""

import unittest
from types import SimpleNamespace

from studypilot.agent import run_agent
from studypilot.config import AgentConfig
from studypilot.gemini import GeminiClient
from studypilot.state import Status, StopReason
from studypilot.trace import Trace


class FakeAPIError(Exception):
    def __init__(self, code):
        super().__init__("simulated")
        self.code = code


class FakeSDK:
    def __init__(self, outcomes):
        self.outcomes, self.requests, self.models = list(outcomes), [], self
        self.requests = []

    def generate_content(self, **kwargs):
        self.requests.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def model_turn(*calls, text=None, tokens=50):
    """A Gemini-like response; `content` is the object the client must replay later."""
    function_calls = [SimpleNamespace(name=n, args=a) for n, a in calls]
    parts = [SimpleNamespace(text=text, thought=False, function_call=fc) for fc in function_calls] or [
        SimpleNamespace(text=text, thought=False, function_call=None)
    ]
    content = SimpleNamespace(role="model", parts=parts)
    return SimpleNamespace(
        text=text, function_calls=function_calls or None, prompt_feedback=None,
        usage_metadata=SimpleNamespace(total_token_count=tokens),
        candidates=[SimpleNamespace(content=content)],
    ), content


class TestFullStack(unittest.TestCase):
    def build(self, outcomes, max_retries=2):
        sdk, sleeps, trace = FakeSDK(outcomes), [], Trace()
        config = AgentConfig(llm_max_retries=max_retries, model_fast="fast-model")
        client = GeminiClient(config, client=sdk, trace=trace, sleep=sleeps.append)
        return config, client, sdk, sleeps, trace

    def test_workflow_survives_a_transient_api_error_and_replays_model_content(self):
        first, first_content = model_turn(("get_student_courses", {"student_id": "S001"}))
        second, second_content = model_turn(
            ("get_course_deadlines", {"course_id": "AI101"}),
            ("get_course_deadlines", {"course_id": "ML201"}),
        )
        final, _ = model_turn(text="Deadlines: 10 Dec, 12 Dec, 15 Dec, 18 Dec.")
        config, client, sdk, sleeps, trace = self.build([FakeAPIError(503), first, second, final])

        result = run_agent("Plan for S001", config, client, trace)

        self.assertEqual((result.status, result.stop_reason), (Status.UNVERIFIED, StopReason.GOAL_COMPLETED))
        self.assertEqual(result.state.tool_calls, 3)
        self.assertEqual(len(sleeps), 1)  # the 503 was retried once, invisibly to the agent
        self.assertEqual([e["event"] for e in trace.events if e["event"] == "llm_retry"], ["llm_retry"])
        self.assertEqual(len(sdk.requests), 4)  # 503, then three successful model calls

        # Request 3 (index 2) is the one after the first tool round: the model's own
        # content object must be in the history, followed by the function response.
        history = sdk.requests[2]["contents"]
        self.assertIs(history[1], first_content)
        self.assertEqual(history[2]["parts"][0]["function_response"]["name"], "get_student_courses")
        self.assertEqual(history[2]["parts"][0]["function_response"]["response"], {"result": ["AI101", "ML201"]})

        # Final request: both parallel results are in ONE user turn after the model's content.
        last = sdk.requests[3]["contents"]
        self.assertIs(last[3], second_content)
        self.assertEqual(len(last[4]["parts"]), 2)

    def test_structured_plan_arrives_as_a_function_call_through_the_client(self):
        tasks = [
            {"date": "2026-12-10", "course_id": "AI101", "task": "Submit the lab report", "hours": 3.0, "kind": "assignment"},
            {"date": "2026-12-12", "course_id": "ML201", "task": "Hand in the assignment", "hours": 3.0, "kind": "assignment"},
            {"date": "2026-12-15", "course_id": "AI101", "task": "Sit the final exam", "hours": 2.0, "kind": "exam"},
            {"date": "2026-12-18", "course_id": "ML201", "task": "Sit the final exam", "hours": 2.0, "kind": "exam"},
        ]
        turns = [
            model_turn(("get_student_courses", {"student_id": "S001"}))[0],
            model_turn(("get_course_deadlines", {"course_id": "AI101"}), ("get_course_deadlines", {"course_id": "ML201"}))[0],
            model_turn(("submit_plan", {"student_id": "S001", "tasks": tasks, "notes": "Draft"}))[0],
        ]
        config, client, sdk, sleeps, trace = self.build(turns)
        result = run_agent("Plan for S001", config, client, trace)
        self.assertEqual(result.stop_reason, StopReason.GOAL_COMPLETED)
        self.assertEqual(result.status, Status.COMPLETED)
        self.assertEqual(len(result.plan.tasks), 4)
        self.assertEqual(result.plan.total_hours(), 10.0)
        offered = {d["name"] for d in sdk.requests[0]["config"]["tools"][0]["function_declarations"]}
        self.assertTrue({"submit_plan", "ask_user", "get_student_courses"} <= offered)
        self.assertIn("no plan yet", sdk.requests[0]["config"]["system_instruction"])
        self.assertIn("Look up the student's courses", sdk.requests[1]["config"]["system_instruction"])

    def test_persistent_api_failure_ends_the_run_safely(self):
        config, client, sdk, sleeps, trace = self.build([FakeAPIError(503)] * 5, max_retries=2)
        result = run_agent("Plan for S001", config, client, trace)
        self.assertEqual((result.status, result.stop_reason), (Status.FAILED, StopReason.LLM_FAILURE))
        self.assertEqual(len(sdk.requests), 3)  # 1 attempt + 2 retries
        self.assertEqual(len(sleeps), 2)

    def test_rejected_key_is_not_retried_and_stops_the_run(self):
        config, client, sdk, sleeps, trace = self.build([FakeAPIError(401), FakeAPIError(401)])
        result = run_agent("Plan for S001", config, client, trace)
        self.assertEqual(result.stop_reason, StopReason.LLM_FAILURE)
        self.assertEqual((len(sdk.requests), sleeps), (1, []))


if __name__ == "__main__":
    unittest.main()
