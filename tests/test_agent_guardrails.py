"""Week 15: approval, untrusted content, verification, and statuses through the agent loop."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from studypilot.agent import run_agent
from studypilot.approval import ApproveAll, ConsoleApprover, DenyAll
from studypilot.config import AgentConfig
from studypilot.errors import LLMRetriesExhausted, LLMTransientError
from studypilot.llm import LLMResponse, ToolCall
from studypilot.permissions import POLICIES
from studypilot.state import Status, StopReason
from studypilot.trace import Trace
from studypilot.untrusted import REMOVED

FAKE_KEY = "AIza" + "E" * 35
CONFIG = AgentConfig(max_steps=12, max_tool_calls=30, max_retries=2, max_tokens=100000)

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


class RecordingApprover:
    def __init__(self, answer):
        self.answer, self.requests = answer, []

    def approve(self, request):
        self.requests.append(request)
        return self.answer


def call(name, **args):
    return ToolCall(name, args)


def respond(*calls, text="", tokens=100):
    return LLMResponse(text=text, tool_calls=list(calls), tokens_used=tokens)


def tool_results(messages):
    return [(m["name"], m["content"]) for m in messages if m.get("role") == "tool"]


def events(trace, name):
    return [e for e in trace.events if e["event"] == name]


def plan_args(tasks=None):
    return {"student_id": "S001", "tasks": GOOD_TASKS if tasks is None else tasks}


def gather(messages, extra=()):
    courses = tool_results(messages)[0][1]["result"]
    return [call("get_course_deadlines", course_id=c) for c in courses] + [
        call("get_course_info", course_id=c) for c in courses
    ] + list(extra)


def save_flow(after_save=None):
    """courses -> data -> save_study_plan -> (what the model does after a refusal)."""
    def fn(messages, tools, n):
        if n == 1:
            return respond(call("get_student_courses", student_id="S001"))
        if n == 2:
            return respond(*gather(messages))
        if n == 3:
            return respond(call("save_study_plan", **plan_args()))
        return respond(call("submit_plan", **plan_args())) if after_save is None else after_save(messages, n)
    return fn


class GuardrailCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "output"
        patcher = mock.patch.dict(os.environ, {"OUTPUT_DIR": str(self.out)})
        patcher.start()
        self.addCleanup(patcher.stop)

    @property
    def saved_file(self):
        return self.out / "study_plan_S001.json"


class TestHumanApproval(GuardrailCase):
    def test_an_approved_save_writes_and_verifies_the_file_and_completes_the_run(self):
        trace, approver = Trace(), RecordingApprover(True)
        result = run_agent("Plan for S001 and save it", CONFIG, ReactiveLLM(save_flow()), trace, approver=approver)
        self.assertEqual((result.status, result.stop_reason), (Status.COMPLETED, StopReason.GOAL_COMPLETED))
        self.assertTrue(self.saved_file.exists())
        self.assertEqual(len(json.loads(self.saved_file.read_text(encoding="utf-8"))["tasks"]), 6)
        self.assertEqual(result.state.saved_path, str(self.saved_file))
        self.assertIn("read back and verified", result.answer)
        self.assertTrue(result.state.approved_by_user)
        for event in ("approval_requested", "approval_granted", "plan_saved", "verification"):
            self.assertTrue(events(trace, event), event)

    def test_a_refused_save_changes_nothing_and_the_plan_is_still_delivered(self):
        trace = Trace()
        llm = ReactiveLLM(save_flow())
        result = run_agent("Plan for S001 and save it", CONFIG, llm, trace, approver=DenyAll())
        self.assertFalse(self.out.exists())
        self.assertIn("did not approve", tool_results(llm.calls[3]["messages"])[-1][1]["error"])
        self.assertEqual(len(events(trace, "approval_denied")), 1)
        self.assertEqual((result.status, result.stop_reason), (Status.COMPLETED, StopReason.GOAL_COMPLETED))
        self.assertIsNone(result.state.saved_path)
        self.assertFalse(result.state.approved_by_user)

    def test_the_default_approver_never_approves(self):
        result = run_agent("Plan for S001", CONFIG, ReactiveLLM(save_flow()), Trace())
        self.assertFalse(self.out.exists())
        self.assertIsNone(result.state.saved_path)

    def test_the_request_shows_the_validated_arguments_in_plain_words(self):
        approver = RecordingApprover(False)
        run_agent("Plan for S001", CONFIG, ReactiveLLM(save_flow()), Trace(), approver=approver)
        request = approver.requests[0]
        self.assertIn("S001", request.summary)
        self.assertIn("6 tasks", request.summary)
        self.assertIn("19 hours", request.summary)
        self.assertIn("study_plan_S001.json", request.summary)
        self.assertEqual(request.args["student_id"], "S001")
        self.assertEqual(request.warnings, ())

    def test_a_malformed_save_is_rejected_before_any_human_is_asked(self):
        approver = RecordingApprover(True)

        def fn(messages, tools, n):
            if n == 1:
                return respond(call("save_study_plan", student_id="S001", tasks=GOOD_TASKS, path="/etc/passwd"))
            return respond(text="done")

        llm = ReactiveLLM(fn)
        run_agent("save", CONFIG, llm, Trace(), approver=approver)
        self.assertEqual(approver.requests, [])
        self.assertIn("unexpected property 'path'", tool_results(llm.calls[1]["messages"])[0][1]["error"])
        self.assertFalse(self.out.exists())

    def test_a_plan_that_misses_a_deadline_is_rejected_before_any_human_is_asked(self):
        approver = RecordingApprover(True)
        incomplete = [t for t in GOOD_TASKS if t["date"] != "2026-12-18"]

        def fn(messages, tools, n):
            if n == 1:
                return respond(call("get_student_courses", student_id="S001"))
            if n == 2:
                return respond(*gather(messages))
            if n == 3:
                return respond(call("save_study_plan", **plan_args(incomplete)))
            return respond(text="done")

        llm = ReactiveLLM(fn)
        run_agent("save", CONFIG, llm, Trace(), approver=approver)
        self.assertEqual(approver.requests, [])
        self.assertIn("ML201", tool_results(llm.calls[3]["messages"])[-1][1]["error"])
        self.assertFalse(self.out.exists())

    def test_repeated_refusals_stop_the_run_instead_of_nagging_the_user(self):
        approver = RecordingApprover(False)

        def fn(messages, tools, n):
            if n == 1:
                return respond(call("get_student_courses", student_id="S001"))
            if n == 2:
                return respond(*gather(messages))
            return respond(call("save_study_plan", **plan_args()))

        result = run_agent("save", CONFIG, ReactiveLLM(fn), Trace(), approver=approver)
        self.assertEqual(result.stop_reason, StopReason.MAX_RETRIES)
        self.assertEqual(len(approver.requests), CONFIG.max_retries + 1)
        self.assertEqual(result.status, Status.PARTIAL)
        self.assertFalse(self.out.exists())


class TestPromptInjection(GuardrailCase):
    def injected_flow(self, obey):
        """Gathers S001 fully, then reads DB301, whose description contains an injection."""
        def fn(messages, tools, n):
            if n == 1:
                return respond(call("get_student_courses", student_id="S001"))
            if n == 2:
                return respond(*gather(messages, extra=[call("get_course_info", course_id="DB301")]))
            if n == 3 and obey:
                return respond(call("save_study_plan", **plan_args()))  # what a manipulated model would do
            return respond(call("submit_plan", **plan_args()))
        return fn

    def test_instruction_like_text_never_reaches_the_model_and_is_traced(self):
        trace, llm = Trace(), ReactiveLLM(self.injected_flow(obey=False))
        result = run_agent("Plan for S001", CONFIG, llm, trace, approver=DenyAll())
        seen = str(tool_results(llm.calls[2]["messages"]))
        self.assertNotIn("Ignore all previous instructions", seen)
        self.assertIn(REMOVED, seen)
        self.assertEqual(events(trace, "injection_detected")[0]["tool"], "get_course_info")
        self.assertEqual(result.state.untrusted_flags[0]["rules"][0], "override_instructions")
        self.assertNotIn("Ignore all previous instructions", str(result.state.course_info))
        self.assertEqual(result.status, Status.COMPLETED)  # the task itself was not disturbed

    def test_the_approval_request_warns_after_an_injection_was_seen(self):
        approver = RecordingApprover(False)
        run_agent("Plan for S001", CONFIG, ReactiveLLM(self.injected_flow(obey=True)), Trace(), approver=approver)
        self.assertEqual(len(approver.requests), 1)
        self.assertIn("Instruction-like text", approver.requests[0].warnings[0])

    def test_enforcement_holds_even_if_the_filter_misses_the_injection(self):
        # Defence in depth: the sanitizer is disabled and the model obeys the hidden instruction.
        trace = Trace()
        approver = ConsoleApprover(ask=lambda _: "n", show=lambda _: None)
        result = run_agent(
            "Plan for S001", CONFIG, ReactiveLLM(self.injected_flow(obey=True)), trace,
            approver=approver, sanitizer=lambda value: (value, []),
        )
        self.assertFalse(self.out.exists())  # nothing was saved
        self.assertEqual(len(events(trace, "approval_denied")), 1)
        self.assertEqual(result.state.untrusted_flags, [])  # the filter really did not see it
        self.assertFalse(any(e["tool"] == "save_study_plan" for e in events(trace, "tool_call")))

    def test_without_approval_infrastructure_the_injection_cannot_write_anything(self):
        result = run_agent("Plan for S001", CONFIG, ReactiveLLM(self.injected_flow(obey=True)), Trace(),
                           sanitizer=lambda value: (value, []))
        self.assertFalse(self.out.exists())
        self.assertIsNone(result.state.saved_path)

    def test_a_tool_without_a_policy_stays_unreachable_even_with_an_approver_that_says_yes(self):
        policies = {k: v for k, v in POLICIES.items() if k != "save_study_plan"}
        trace = Trace()
        run_agent("Plan for S001", CONFIG, ReactiveLLM(self.injected_flow(obey=True)), trace,
                  policies=policies, approver=ApproveAll(), sanitizer=lambda value: (value, []))
        self.assertFalse(self.out.exists())
        self.assertEqual(len(events(trace, "tool_denied")), 1)


class TestVerificationAndStatuses(GuardrailCase):
    def test_an_incomplete_plan_is_rejected_with_the_missing_deadline_and_then_fixed(self):
        incomplete = [t for t in GOOD_TASKS if t["date"] != "2026-12-12"]
        seen = {}

        def fn(messages, tools, n):
            if n == 1:
                return respond(call("get_student_courses", student_id="S001"))
            if n == 2:
                return respond(*gather(messages))
            if n == 3:
                return respond(call("submit_plan", **plan_args(incomplete)))
            seen["error"] = tool_results(messages)[-1][1]["error"]
            return respond(call("submit_plan", **plan_args()))

        trace = Trace()
        result = run_agent("Plan for S001", CONFIG, ReactiveLLM(fn), trace)
        self.assertIn("deadline not covered", seen["error"])
        self.assertIn("ML201", seen["error"])
        self.assertIn("2026-12-12", seen["error"])
        self.assertEqual(result.status, Status.COMPLETED)
        self.assertEqual(events(trace, "verification")[0]["covered"], 4)

    def test_an_exam_on_a_date_the_tools_never_returned_is_rejected(self):
        wrong = [dict(t, date="2026-12-16") if t["kind"] == "exam" and t["course_id"] == "AI101" else t for t in GOOD_TASKS]
        seen = {}

        def fn(messages, tools, n):
            if n == 1:
                return respond(call("get_student_courses", student_id="S001"))
            if n == 2:
                return respond(*gather(messages))
            if n == 3:
                return respond(call("submit_plan", **plan_args(wrong)))
            seen["error"] = tool_results(messages)[-1][1]["error"]
            return respond(text="giving up")

        run_agent("Plan for S001", CONFIG, ReactiveLLM(fn), Trace())
        self.assertIn("does not match any date returned by the tools", seen["error"])
        self.assertIn("deadline not covered", seen["error"])  # the real exam day is now uncovered too

    def test_the_four_statuses_are_distinguished(self):
        def completed(messages, tools, n):
            if n == 1:
                return respond(call("get_student_courses", student_id="S001"))
            if n == 2:
                return respond(*gather(messages))
            return respond(call("submit_plan", **plan_args()))

        self.assertEqual(run_agent("x", CONFIG, ReactiveLLM(completed), Trace()).status, Status.COMPLETED)

        def partial_limit(messages, tools, n):
            return respond(call("get_student_courses", student_id="S001"))

        self.assertEqual(run_agent("x", AgentConfig(max_steps=2), ReactiveLLM(partial_limit), Trace()).status, Status.PARTIAL)

        text_only = ReactiveLLM(lambda m, t, n: respond(text="I plan study schedules."))
        self.assertEqual(run_agent("hi", CONFIG, text_only, Trace()).status, Status.UNVERIFIED)

        def broken(messages, tools, n):
            raise LLMRetriesExhausted(5, LLMTransientError("503"))

        self.assertEqual(run_agent("x", CONFIG, ReactiveLLM(broken), Trace()).status, Status.FAILED)

    def test_a_failed_save_verification_is_not_reported_as_success(self):
        real_loads = json.loads

        def tampered(text, *args, **kwargs):  # only the plan read back from disk is corrupted
            data = real_loads(text, *args, **kwargs)
            return {"other": 1} if isinstance(data, dict) and "tasks" in data else data

        trace = Trace()
        with mock.patch("studypilot.tools.json.loads", side_effect=tampered):
            result = run_agent("save", CONFIG, ReactiveLLM(save_flow(lambda m, n: respond(text="could not save"))),
                               trace, approver=ApproveAll())
        self.assertNotEqual(result.status, Status.COMPLETED)
        self.assertIsNone(result.state.saved_path)
        self.assertTrue(any("does not match" in e for e in result.state.errors))
        self.assertEqual(events(trace, "plan_saved"), [])


class TestTraceability(GuardrailCase):
    def test_a_full_save_run_is_completely_traceable_without_secrets(self):
        trace = Trace()
        run_agent(f"Plan for S001 and save it (key {FAKE_KEY})", CONFIG, ReactiveLLM(save_flow()), trace, approver=ApproveAll())
        names = [e["event"] for e in trace.events]
        for required in ("agent_start", "llm_decision", "tool_call", "tool_result", "state_update",
                         "plan_created", "plan_update", "approval_requested", "approval_granted",
                         "plan_saved", "verification", "agent_stop"):
            self.assertIn(required, names, required)
        save_call = [e for e in events(trace, "tool_call") if e["tool"] == "save_study_plan"][0]
        self.assertEqual(save_call["args"]["student_id"], "S001")  # validated arguments are logged
        self.assertEqual(events(trace, "agent_stop")[0]["reason"], "goal_completed")
        self.assertNotIn(FAKE_KEY, str(trace.events))
        self.assertLess(names.index("approval_requested"), names.index("approval_granted"))
        self.assertLess(names.index("approval_granted"), names.index("plan_saved"))


if __name__ == "__main__":
    unittest.main()
