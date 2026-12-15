"""Week 14: planning, adaptation, ask_user, and the structured final plan, through the agent loop."""

import unittest

from studypilot.agent import CONTROL_TOOLS, run_agent
from studypilot.config import AgentConfig
from studypilot.gemini import to_function_declarations
from studypilot.llm import LLMResponse, ToolCall
from studypilot.state import Status, StopReason
from studypilot.tools import TOOLS, ToolSpec
from studypilot.trace import Trace

CONFIG = AgentConfig(max_steps=10, max_tool_calls=20, max_retries=2, max_tokens=50000)

GOOD_TASKS = [
    {"date": "2026-12-10", "course_id": "AI101", "task": "Finish and submit the agents lab report", "hours": 3, "kind": "assignment"},
    {"date": "2026-12-12", "course_id": "ML201", "task": "Complete the model evaluation assignment", "hours": 4, "kind": "assignment"},
    {"date": "2026-12-14", "course_id": "AI101", "task": "Revise for the final exam", "hours": 4, "kind": "exam_prep"},
    {"date": "2026-12-15", "course_id": "AI101", "task": "Sit the AI101 final exam", "hours": 2, "kind": "exam"},
    {"date": "2026-12-17", "course_id": "ML201", "task": "Revise for the final exam", "hours": 4, "kind": "exam_prep"},
    {"date": "2026-12-18", "course_id": "ML201", "task": "Sit the ML201 final exam", "hours": 2, "kind": "exam"},
]


class ReactiveLLM:
    def __init__(self, fn):
        self.fn, self.calls = fn, []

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


def plan_args(student="S001", tasks=None, notes=""):
    args = {"student_id": student, "tasks": GOOD_TASKS if tasks is None else tasks}
    if notes:
        args["notes"] = notes
    return args


def gather_both_courses(messages):
    courses = tool_results(messages)[0][1]["result"]
    return [call("get_course_deadlines", course_id=c) for c in courses] + [
        call("get_course_info", course_id=c) for c in courses
    ]


def registry_where_ml201_deadlines_fail():
    original = TOOLS["get_course_deadlines"]

    def deadlines(course_id, on_or_after=None):
        if course_id == "ML201":
            return {"error": "Deadline service unavailable"}
        return original.func(course_id, on_or_after)

    return {**TOOLS, "get_course_deadlines": ToolSpec(
        name=original.name, func=deadlines, description=original.description, parameters=original.parameters)}


def standard_planner(messages, tools, n):
    results = tool_results(messages)
    if not results:
        return respond(call("get_student_courses", student_id="S001"))
    if len(results) == 1:
        return respond(*gather_both_courses(messages))
    return respond(call("submit_plan", **plan_args()))


class TestPlanningWorkflow(unittest.TestCase):
    def test_complete_workflow_ends_with_a_validated_structured_plan(self):
        trace = Trace()
        result = run_agent("Plan for S001", CONFIG, ReactiveLLM(standard_planner), trace)
        self.assertEqual((result.status, result.stop_reason), (Status.COMPLETED, StopReason.GOAL_COMPLETED))
        self.assertEqual(
            {k: result.state.verification[k] for k in ("covered", "total")}, {"covered": 4, "total": 4}
        )
        self.assertEqual(len(result.plan.tasks), 6)
        self.assertEqual(result.plan.total_hours(), 19)
        self.assertEqual(result.missing, [])
        self.assertIn("2026-12-10  AI101", result.answer)
        self.assertEqual(result.state.final_plan, result.plan)
        self.assertTrue(all(s.status == "done" for s in result.state.plan if s.required))
        self.assertEqual(result.state.steps, 3)
        for event in ("plan_created", "plan_expanded", "plan_update", "plan_submitted"):
            self.assertTrue(events(trace, event), event)

    def test_progress_is_shown_to_the_model_and_changes_every_step(self):
        llm = ReactiveLLM(standard_planner)
        run_agent("Plan for S001", CONFIG, llm, Trace())
        first, second, third = (c["messages"][0]["content"] for c in llm.calls)
        self.assertIn("no plan yet", first)
        self.assertIn("[done] Look up the student's courses", second)
        self.assertIn("[pending] Get deadlines for ML201", second)
        self.assertIn("[done] Get deadlines for ML201", third)

    def test_decomposition_follows_the_observation(self):
        def fn(messages, tools, n):
            results = tool_results(messages)
            if not results:
                return respond(call("get_student_courses", student_id="S003"))
            return respond(text="S003 has no courses, so there is nothing to plan.")

        result = run_agent("Plan for S003", CONFIG, ReactiveLLM(fn), Trace())
        self.assertEqual([s.key for s in result.state.plan], ["courses", "submit"])
        self.assertEqual(result.state.tool_calls, 1)


class TestSubmitValidation(unittest.TestCase):
    def test_early_submission_is_rejected_then_the_model_continues_gathering(self):
        seen = {}

        def fn(messages, tools, n):
            results = tool_results(messages)
            if n == 1:
                return respond(call("get_student_courses", student_id="S001"))
            if n == 2:
                return respond(call("submit_plan", **plan_args()))
            if n == 3:
                seen["error"] = results[-1][1]["error"]
                return respond(*gather_both_courses(messages[:4]))
            return respond(call("submit_plan", **plan_args()))

        result = run_agent("Plan for S001", CONFIG, ReactiveLLM(fn), Trace())
        self.assertIn("cannot submit yet", seen["error"])
        self.assertIn("Get deadlines for AI101", seen["error"])
        self.assertEqual(result.stop_reason, StopReason.GOAL_COMPLETED)
        self.assertEqual(result.state.steps, 4)

    def test_invalid_plan_is_explained_and_the_model_can_fix_it(self):
        bad = [dict(GOOD_TASKS[0], date="2026-02-30", hours=99)] + GOOD_TASKS[1:]
        seen = {}

        def fn(messages, tools, n):
            results = tool_results(messages)
            if n == 1:
                return respond(call("get_student_courses", student_id="S001"))
            if n == 2:
                return respond(*gather_both_courses(messages))
            if n == 3:
                return respond(call("submit_plan", **plan_args(tasks=bad)))
            seen["error"] = results[-1][1]["error"]
            return respond(call("submit_plan", **plan_args()))

        trace = Trace()
        result = run_agent("Plan for S001", CONFIG, ReactiveLLM(fn), trace)
        self.assertIn("YYYY-MM-DD", seen["error"])
        self.assertIn("<= 12", seen["error"])  # all problems reported together
        self.assertEqual(len(events(trace, "tool_rejected")), 1)
        self.assertEqual(result.stop_reason, StopReason.GOAL_COMPLETED)
        self.assertEqual(result.state.retries, 0)

    def test_plan_for_another_student_or_unknown_course_is_rejected(self):
        wrong = [dict(GOOD_TASKS[0], course_id="CS999")] + GOOD_TASKS[1:]
        errors = []

        def fn(messages, tools, n):
            results = tool_results(messages)
            if n == 1:
                return respond(call("get_student_courses", student_id="S001"))
            if n == 2:
                return respond(*gather_both_courses(messages))
            if n == 3:
                return respond(call("submit_plan", **plan_args(student="S002")))
            if n == 4:
                errors.append(results[-1][1]["error"])
                return respond(call("submit_plan", **plan_args(tasks=wrong)))
            errors.append(results[-1][1]["error"])
            return respond(call("submit_plan", **plan_args()))

        result = run_agent("Plan for S001", CONFIG, ReactiveLLM(fn), Trace())
        self.assertIn("belongs to S001", errors[0])
        self.assertIn("CS999", errors[1])
        self.assertEqual(result.stop_reason, StopReason.GOAL_COMPLETED)


class TestAdaptation(unittest.TestCase):
    def partial_planner(self, include_failed_course_first):
        def fn(messages, tools, n):
            if n == 1:
                return respond(call("get_student_courses", student_id="S001"))
            if n == 2:
                return respond(*gather_both_courses(messages))
            ai_only = [t for t in GOOD_TASKS if t["course_id"] == "AI101"]
            if include_failed_course_first and n == 3:
                return respond(call("submit_plan", **plan_args()))  # includes ML201 tasks
            return respond(call("submit_plan", **plan_args(tasks=ai_only, notes="ML201 deadlines were unavailable.")))
        return fn

    def test_failed_lookup_leads_to_a_partial_plan_that_names_the_gap(self):
        trace = Trace()
        llm = ReactiveLLM(self.partial_planner(False))
        result = run_agent("Plan for S001", CONFIG, llm, trace, registry=registry_where_ml201_deadlines_fail())
        self.assertEqual((result.status, result.stop_reason), (Status.PARTIAL, StopReason.GOAL_COMPLETED))
        self.assertEqual(len(result.plan.tasks), 3)
        self.assertEqual(len(result.missing), 1)
        self.assertIn("ML201", result.missing[0])
        self.assertIn("Not included because the data could not be retrieved", result.answer)
        self.assertEqual([s.status for s in result.state.plan if s.key == "deadlines:ML201"], ["failed"])
        self.assertTrue(events(trace, "replan"))

    def test_the_model_cannot_plan_tasks_for_a_course_whose_data_failed(self):
        llm = ReactiveLLM(self.partial_planner(True))
        trace = Trace()
        result = run_agent("Plan for S001", CONFIG, llm, trace, registry=registry_where_ml201_deadlines_fail())
        rejection = tool_results(llm.calls[3]["messages"])[-1][1]["error"]
        self.assertIn("no verified data for ML201", rejection)
        self.assertEqual(len(events(trace, "tool_rejected")), 1)
        self.assertEqual(result.status, Status.PARTIAL)
        self.assertTrue(all(t.course_id == "AI101" for t in result.plan.tasks))

    def test_submit_after_a_failed_course_lookup_is_refused_until_the_limit(self):
        def fn(messages, tools, n):
            if n == 1:
                return respond(call("get_student_courses", student_id="S999"))
            return respond(call("submit_plan", **plan_args("S999")))

        llm = ReactiveLLM(fn)
        result = run_agent("Plan for S999", CONFIG, llm, Trace())
        self.assertEqual(result.stop_reason, StopReason.MAX_RETRIES)
        self.assertEqual(result.status, Status.FAILED)
        self.assertIsNone(result.plan)
        self.assertIn("Plan progress", result.answer)


class TestAskUser(unittest.TestCase):
    def test_missing_information_ends_the_run_with_a_question(self):
        question = "Which student ID should I plan for?"
        llm = ReactiveLLM(lambda m, t, n: respond(call("ask_user", question=question)))
        trace = Trace()
        result = run_agent("Plan my week", CONFIG, llm, trace)
        self.assertEqual((result.status, result.stop_reason), (Status.PARTIAL, StopReason.NEEDS_INFO))
        self.assertEqual(result.answer, question)
        self.assertEqual(result.state.pending_question, question)
        self.assertEqual((result.state.tool_calls, result.state.steps), (0, 1))
        self.assertEqual(events(trace, "agent_stop")[0]["reason"], "needs_info")

    def test_an_empty_question_is_rejected_and_the_model_can_retry(self):
        def fn(messages, tools, n):
            if n == 1:
                return respond(call("ask_user", question=""))
            return respond(call("ask_user", question="Which student ID?"))

        llm = ReactiveLLM(fn)
        result = run_agent("Plan my week", CONFIG, llm, Trace())
        self.assertIn("Invalid tool call", tool_results(llm.calls[1]["messages"])[0][1]["error"])
        self.assertEqual(result.stop_reason, StopReason.NEEDS_INFO)


class TestSafeStopsAndDeclarations(unittest.TestCase):
    def test_a_limit_stop_shows_plan_progress_and_is_not_success(self):
        llm = ReactiveLLM(lambda m, t, n: respond(call("get_student_courses", student_id="S001")))
        result = run_agent("Plan for S001", AgentConfig(max_steps=3), llm, Trace())
        self.assertEqual((result.status, result.stop_reason), (Status.PARTIAL, StopReason.MAX_STEPS))
        self.assertIn("Plan progress", result.answer)
        self.assertIn("not complete", result.answer)
        self.assertIsNone(result.plan)

    def test_control_actions_are_offered_to_the_model_and_sent_without_unsupported_keywords(self):
        llm = ReactiveLLM(lambda m, t, n: respond(text="hi"))
        run_agent("hello", CONFIG, llm, Trace())
        offered = {t["name"] for t in llm.calls[0]["tools"]}
        self.assertTrue({"ask_user", "submit_plan"} <= offered)
        declarations = to_function_declarations([
            {"name": s.name, "description": s.description, "parameters": s.parameters}
            for s in CONTROL_TOOLS.values()
        ])
        sent = str(declarations)
        for keyword in ("'pattern'", "'minimum'", "'maximum'", "'minLength'", "'minItems'", "'format'"):
            self.assertNotIn(keyword, sent)
        self.assertIn("'enum'", sent)       # allowed task kinds survive
        self.assertIn("'description'", sent)  # guidance for the model survives
        self.assertIn("'required'", sent)

    def test_control_actions_do_not_use_the_data_tool_budget(self):
        llm = ReactiveLLM(lambda m, t, n: respond(call("ask_user", question="Which student ID?")))
        result = run_agent("x", AgentConfig(max_tool_calls=1), llm, Trace())
        self.assertEqual(result.stop_reason, StopReason.NEEDS_INFO)


if __name__ == "__main__":
    unittest.main()
