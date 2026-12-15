"""The mock data is dated December 2026; defenses and demos happen on or after those dates."""

import io
import os
import unittest
from contextlib import redirect_stdout
from unittest import mock

from studypilot.__main__ import main
from studypilot.agent import run_agent
from studypilot.config import AgentConfig
from studypilot.llm import LLMResponse, ToolCall
from studypilot.plan import StudyPlan, StudyTask
from studypilot.planning import check_plan_consistency
from studypilot.state import AgentState, Status
from studypilot.trace import Trace
from studypilot.verification import verify_plan

CONFIG = AgentConfig(max_steps=12, max_tool_calls=30, max_retries=2, max_tokens=100000)
DEADLINES = {
    "AI101": [{"date": "2026-12-10", "title": "Lab", "weight": 0.2}, {"date": "2026-12-15", "title": "Exam", "weight": 0.5}],
    "ML201": [{"date": "2026-12-12", "title": "Assignment", "weight": 0.25}],
}


def state_on(today):
    state = AgentState(goal="x")
    state.deadlines, state.courses, state.today = DEADLINES, ["AI101", "ML201"], today
    return state


def plan_of(*tasks):
    return StudyPlan("S001", tuple(StudyTask(d, c, "Do the work", 2.0, k) for d, c, k in tasks))


class TestVerificationWithToday(unittest.TestCase):
    def test_deadlines_before_today_are_not_required_and_are_listed(self):
        plan = plan_of(("2026-12-12", "ML201", "assignment"), ("2026-12-15", "AI101", "exam"))
        report = verify_plan(plan, state_on("2026-12-11"))
        self.assertTrue(report.ok)
        self.assertEqual((report.covered, report.total), (2, 2))
        self.assertEqual(report.already_passed, ["AI101 'Lab' (2026-12-10)"])

    def test_a_deadline_due_today_is_still_required(self):
        plan = plan_of(("2026-12-15", "AI101", "exam"))
        report = verify_plan(plan, state_on("2026-12-12"))
        self.assertFalse(report.ok)
        self.assertIn("ML201", report.problems[0])

    def test_without_a_reference_date_everything_is_required(self):
        plan = plan_of(("2026-12-12", "ML201", "assignment"), ("2026-12-15", "AI101", "exam"))
        report = verify_plan(plan, state_on(None))
        self.assertFalse(report.ok)
        self.assertEqual(report.already_passed, [])

    def test_when_everything_has_passed_nothing_is_required(self):
        report = verify_plan(plan_of(("2026-12-30", "AI101", "study")), state_on("2026-12-30"))
        self.assertEqual((report.ok, report.total, len(report.already_passed)), (True, 0, 3))


class TestPastTasks(unittest.TestCase):
    def test_tasks_before_today_are_rejected_only_when_a_date_is_set(self):
        plan = plan_of(("2026-12-10", "AI101", "assignment"))
        problems = check_plan_consistency(plan, state_on("2026-12-11"))
        self.assertTrue(any("before today (2026-12-11)" in p for p in problems))
        self.assertEqual(check_plan_consistency(plan, state_on(None)), [])
        self.assertEqual(check_plan_consistency(plan, state_on("2026-12-10")), [])  # today itself is fine


class ReactiveLLM:
    def __init__(self, fn):
        self.fn, self.calls = fn, []

    def generate(self, messages, tools, *, json_schema=None):
        self.calls.append({"messages": list(messages), "tools": tools})
        return self.fn(messages, tools, len(self.calls))


def call(name, **args):
    return ToolCall(name, args)


def tool_results(messages):
    return [(m["name"], m["content"]) for m in messages if m.get("role") == "tool"]


TASKS_FROM_12_12 = [
    {"date": "2026-12-12", "course_id": "ML201", "task": "Complete the model evaluation assignment", "hours": 4, "kind": "assignment"},
    {"date": "2026-12-14", "course_id": "AI101", "task": "Revise for the final exam", "hours": 4, "kind": "exam_prep"},
    {"date": "2026-12-15", "course_id": "AI101", "task": "Sit the AI101 final exam", "hours": 2, "kind": "exam"},
    {"date": "2026-12-17", "course_id": "ML201", "task": "Revise for the final exam", "hours": 4, "kind": "exam_prep"},
    {"date": "2026-12-18", "course_id": "ML201", "task": "Sit the ML201 final exam", "hours": 2, "kind": "exam"},
]


def flow(tasks):
    def fn(messages, tools, n):
        if n == 1:
            return LLMResponse(tool_calls=[call("get_student_courses", student_id="S001")], tokens_used=10)
        if n == 2:
            courses = tool_results(messages)[0][1]["result"]
            return LLMResponse(tool_calls=[call("get_course_deadlines", course_id=c) for c in courses], tokens_used=10)
        return LLMResponse(tool_calls=[call("submit_plan", student_id="S001", tasks=tasks)], tokens_used=10)
    return fn


class TestAgentWithToday(unittest.TestCase):
    def test_a_plan_from_today_on_is_completed_and_the_passed_deadline_is_reported(self):
        result = run_agent("Plan for S001", CONFIG, ReactiveLLM(flow(TASKS_FROM_12_12)), Trace(), today="2026-12-11")
        self.assertEqual(result.status, Status.COMPLETED)
        self.assertIn("Already passed (not planned)", result.answer)
        self.assertIn("AI101 'Agents lab report' (2026-12-10)", result.answer)

    def test_a_task_in_the_past_is_rejected_with_the_reason(self):
        past = [dict(TASKS_FROM_12_12[0], date="2026-12-10")] + TASKS_FROM_12_12[1:]
        seen = {}

        def fn(messages, tools, n):
            if n >= 4:
                seen["error"] = tool_results(messages)[-1][1]["error"]
                return LLMResponse(text="cannot fix", tokens_used=10)
            return flow(past)(messages, tools, n)

        run_agent("Plan for S001", CONFIG, ReactiveLLM(fn), Trace(), today="2026-12-11")
        self.assertIn("before today (2026-12-11)", seen["error"])

    def test_the_prompt_tells_the_model_today_and_the_rule(self):
        llm = ReactiveLLM(lambda m, t, n: LLMResponse(text="hi"))
        run_agent("hello", CONFIG, llm, Trace(), today="2026-12-11")
        prompt = llm.calls[0]["messages"][0]["content"]
        self.assertIn("2026-12-11", prompt)
        self.assertIn("Never schedule a task before today", prompt)


class TestCommandLineDate(unittest.TestCase):
    def run_main(self, argv, env=None):
        out = io.StringIO()
        with mock.patch.dict(os.environ, env or {}, clear=False), redirect_stdout(out):
            code = main(argv)
        return code, out.getvalue()

    def test_an_invalid_date_is_refused_before_anything_else_happens(self):
        code, output = self.run_main(["--today", "next friday", "plan"])
        self.assertEqual(code, 1)
        self.assertIn("YYYY-MM-DD", output)

    def test_an_invalid_date_in_the_environment_is_refused_too(self):
        code, output = self.run_main(["plan"], env={"STUDYPILOT_TODAY": "2026-02-30"})
        self.assertEqual(code, 1)
        self.assertIn("Invalid date", output)


if __name__ == "__main__":
    unittest.main()
