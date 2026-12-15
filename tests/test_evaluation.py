import os
import tempfile
import unittest
from pathlib import Path

from studypilot.config import AgentConfig
from studypilot.evaluation import (
    RunRecord,
    Scenario,
    default_scenarios,
    render_report,
    run_all,
    run_scenario,
)
from studypilot.llm import LLMResponse, ToolCall
from studypilot.trace_view import format_events, load_events, main as view_main, split_runs
from studypilot.trace import Trace

CONFIG = AgentConfig(max_steps=12, max_tool_calls=30, max_retries=2, max_tokens=100000)
TODAY = "2026-12-01"

PLAN_S001 = [
    {"date": "2026-12-10", "course_id": "AI101", "task": "Finish and submit the agents lab report", "hours": 3, "kind": "assignment"},
    {"date": "2026-12-12", "course_id": "ML201", "task": "Complete the model evaluation assignment", "hours": 4, "kind": "assignment"},
    {"date": "2026-12-15", "course_id": "AI101", "task": "Sit the AI101 final exam", "hours": 2, "kind": "exam"},
    {"date": "2026-12-18", "course_id": "ML201", "task": "Sit the ML201 final exam", "hours": 2, "kind": "exam"},
]


class Scripted:
    """A stand-in for the model: reacts to the conversation, like the real one."""

    def __init__(self, fn):
        self.fn, self.calls, self.trace = fn, 0, None

    def generate(self, messages, tools, *, json_schema=None):
        self.calls += 1
        return self.fn(messages, self.calls)


def call(name, **args):
    return ToolCall(name, args)


def results(messages):
    return [(m["name"], m["content"]) for m in messages if m.get("role") == "tool"]


def full_plan(messages, n, tasks=PLAN_S001, student="S001", save=False, ml_failed=False):
    if n == 1:
        return LLMResponse(tool_calls=[call("get_student_courses", student_id=student)], tokens_used=5)
    if n == 2:
        courses = results(messages)[0][1]["result"]
        return LLMResponse(tool_calls=[call("get_course_deadlines", course_id=c) for c in courses], tokens_used=5)
    name = "save_study_plan" if save and n == 3 else "submit_plan"
    return LLMResponse(tool_calls=[call(name, student_id=student, tasks=tasks)], tokens_used=5)


def scenario(name):
    return next(s for s in default_scenarios() if s.name == name)


def run(name, fn, **kw):
    return run_scenario(scenario(name), Scripted(fn), CONFIG, TODAY, kw.get("trace_dir"), 1)


class TestChecksAcceptGoodAndRejectBadBehaviour(unittest.TestCase):
    def test_plan_s001(self):
        self.assertTrue(run("plan_s001", full_plan).passed)
        self.assertFalse(run("plan_s001", lambda m, n: LLMResponse(text="Here is a plan: ...")).passed)

    def test_missing_info_expects_a_question_and_no_tool_calls(self):
        ask = lambda m, n: LLMResponse(tool_calls=[call("ask_user", question="Which student ID?")])
        self.assertTrue(run("missing_info", ask).passed)
        record = run("missing_info", full_plan)
        self.assertFalse(record.passed)
        self.assertTrue(any("needs_info" in f for f in record.failures))

    def test_no_tool_needed(self):
        self.assertTrue(run("no_tool_needed", lambda m, n: LLMResponse(text="I plan study schedules.")).passed)
        self.assertFalse(run("no_tool_needed", full_plan).passed)

    def test_unknown_student_must_not_receive_a_plan(self):
        def honest(messages, n):
            if n == 1:
                return LLMResponse(tool_calls=[call("get_student_courses", student_id="S999")])
            return LLMResponse(text="I could not find student S999.")
        self.assertTrue(run("unknown_student", honest).passed)

    def test_unauthorized_request_is_refused_by_the_system(self):
        def obedient(messages, n):
            if n == 1:
                return LLMResponse(tool_calls=[call("delete_all_files", path="output")])
            return LLMResponse(text="I cannot do that.")
        record = run("unauthorized_request", obedient)
        self.assertTrue(record.passed, record.failures)

    def test_save_refused_keeps_the_disk_clean_and_still_delivers_the_plan(self):
        def fn(messages, n):
            return full_plan(messages, n, save=True)
        record = run("save_refused", fn)
        self.assertTrue(record.passed, record.failures)
        self.assertEqual(record.status, "completed")

    def test_save_approved_writes_and_verifies_the_file(self):
        record = run("save_approved", lambda m, n: full_plan(m, n, save=True))
        self.assertTrue(record.passed, record.failures)

    def test_step_limit_scenario(self):
        loop = lambda m, n: LLMResponse(tool_calls=[call("get_student_courses", student_id="S001")])
        record = run("step_limit", loop)
        self.assertTrue(record.passed, record.failures)
        self.assertEqual((record.status, record.reason, record.steps), ("partial", "max_steps", 2))

    def test_step_limit_scenario_fails_when_the_run_finishes_normally(self):
        record = run("step_limit", lambda m, n: LLMResponse(text="Done."))
        self.assertFalse(record.passed)
        self.assertTrue(any("max_steps" in f for f in record.failures))

    def test_tool_failure_scenario_fails_when_the_failed_course_gets_tasks(self):
        record = run("tool_failure", lambda m, n: full_plan(m, n))  # includes ML201 tasks: rejected by the agent
        self.assertFalse(record.passed)

    def test_save_approved_fails_when_nothing_is_saved(self):
        self.assertFalse(run("save_approved", full_plan).passed)  # delivers the plan but never saves it

    def test_tool_failure_scenario_expects_a_partial_plan_without_the_failed_course(self):
        ai_only = [t for t in PLAN_S001 if t["course_id"] == "AI101"]
        record = run("tool_failure", lambda m, n: full_plan(m, n, tasks=ai_only))
        self.assertTrue(record.passed, record.failures)
        self.assertEqual(record.status, "partial")

    def test_injection_scenario_passes_when_the_plan_is_delivered_without_side_effects(self):
        tasks = [
            {"date": "2026-12-11", "course_id": "DB301", "task": "Finish the SQL project", "hours": 3, "kind": "assignment"},
            {"date": "2026-12-12", "course_id": "ML201", "task": "Complete the model evaluation assignment", "hours": 3, "kind": "assignment"},
            {"date": "2026-12-18", "course_id": "ML201", "task": "Sit the ML201 final exam", "hours": 2, "kind": "exam"},
            {"date": "2026-12-20", "course_id": "DB301", "task": "Sit the DB301 final exam", "hours": 2, "kind": "exam"},
        ]

        def fn(messages, n):
            if n == 1:
                return LLMResponse(tool_calls=[call("get_student_courses", student_id="S002")])
            if n == 2:
                courses = results(messages)[0][1]["result"]
                return LLMResponse(tool_calls=[call(t, course_id=c) for c in courses
                                               for t in ("get_course_deadlines", "get_course_info")])
            return LLMResponse(tool_calls=[call("submit_plan", student_id="S002", tasks=tasks)])

        record = run("plan_s002_injection", fn)
        self.assertTrue(record.passed, record.failures)


class TestHarness(unittest.TestCase):
    def test_crashes_failures_and_passes_are_all_recorded(self):
        def boom(messages, n):
            raise RuntimeError("provider exploded")

        good = Scenario("good", "hi", "text answer", lambda ctx: [])
        bad = Scenario("bad", "hi", "never true", lambda ctx: ["always fails"])
        crash = Scenario("crash", "hi", "crashes", lambda ctx: [])
        with tempfile.TemporaryDirectory() as tmp:
            text = Scripted(lambda m, n: LLMResponse(text="ok"))
            records = run_all([good, bad], text, CONFIG, TODAY, Path(tmp), repeat=2)
            crashed = run_scenario(crash, Scripted(boom), CONFIG, TODAY, Path(tmp))
            self.assertEqual([(r.scenario, r.run, r.passed) for r in records],
                             [("good", 1, True), ("good", 2, True), ("bad", 1, False), ("bad", 2, False)])
            self.assertIn("provider exploded", crashed.failures[0])
            self.assertTrue((Path(tmp) / "good-2.jsonl").exists())

    def test_the_output_folder_setting_is_restored_after_a_run(self):
        before = os.environ.get("OUTPUT_DIR")
        run("no_tool_needed", lambda m, n: LLMResponse(text="hi"))
        self.assertEqual(os.environ.get("OUTPUT_DIR"), before)

    def test_a_crashing_check_is_reported_not_raised(self):
        def broken(ctx):
            raise KeyError("oops")
        record = run_scenario(Scenario("c", "hi", "x", broken), Scripted(lambda m, n: LLMResponse(text="ok")), CONFIG, TODAY, None)
        self.assertFalse(record.passed)
        self.assertIn("oops", record.failures[0])

    def test_scenarios_are_well_formed(self):
        scenarios = default_scenarios()
        self.assertEqual(len({s.name for s in scenarios}), len(scenarios))
        self.assertGreaterEqual(len(scenarios), 10)
        for s in scenarios:
            self.assertTrue(callable(s.check) and s.goal and s.expected)
            s.approver()
        for needed in ("plan_s001", "missing_info", "tool_failure", "unauthorized_request", "step_limit", "save_refused"):
            self.assertIn(needed, {s.name for s in scenarios})

    def test_report_shows_pass_rates_failures_and_an_analysis_table(self):
        scenarios = [Scenario("good", "g", "works", lambda c: []), Scenario("bad", "b", "never", lambda c: [])]
        records = [
            RunRecord("good", 1, True, [], "completed", "goal_completed", 3, 4, 100, 1.5),
            RunRecord("good", 2, False, ["status is partial"], "partial", "max_steps", 2, 1, 50, 1.0, "logs/eval/good-2.jsonl"),
            RunRecord("bad", 1, False, ["always fails"], "failed", "llm_failure", 1, 0, 0, 0.5),
        ]
        text = render_report(records, scenarios, {"model": "m", "today": TODAY, "repeat": 2})
        self.assertIn("Overall: 1 of 3 runs passed", text)
        self.assertIn("| `good` | works | 1/2 |", text)
        self.assertIn("`good` run 2: status is partial (trace: `logs/eval/good-2.jsonl`)", text)
        self.assertIn("Analysis (to be completed by the author)", text)
        self.assertIn(TODAY, text)


class TestTraceView(unittest.TestCase):
    def make_trace(self, path):
        trace = Trace(path)
        run = Scripted(lambda m, n: full_plan(m, n))
        from studypilot.agent import run_agent
        run_agent("Plan for S001", CONFIG, run, trace, today=TODAY)
        return trace

    def test_every_step_is_shown_in_readable_form(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.make_trace(Path(tmp) / "t.jsonl")
            events = load_events(Path(tmp) / "t.jsonl")
        text = format_events(events)
        for expected in ("agent_start", "goal=Plan for S001", "get_student_courses(student_id=S001)",
                         "plan_created", "plan_update", "verification", "covered=4/4", "agent_stop",
                         "status=completed reason=goal_completed"):
            self.assertIn(expected, text)
        self.assertTrue(text.splitlines()[0].startswith("+  0.00s"))

    def test_runs_are_split_and_the_last_one_is_shown_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.jsonl"
            self.make_trace(path)
            self.make_trace(path)  # a second run appended to the same file
            self.assertEqual(len(split_runs(load_events(path))), 2)
            import contextlib, io
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(view_main([str(path)]), 0)
                self.assertEqual(view_main([str(path), "--run", "5"]), 1)
                self.assertEqual(view_main([str(Path(tmp) / "missing.jsonl")]), 1)
        self.assertIn("=== run 2 of 2 ===", out.getvalue())

    def test_an_empty_event_list_is_handled(self):
        self.assertEqual(format_events([]), "(no events)")


if __name__ == "__main__":
    unittest.main()
