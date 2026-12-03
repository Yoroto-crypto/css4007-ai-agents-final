import unittest

from studypilot.plan import StudyPlan, StudyTask, render_plan
from studypilot.planning import (
    can_submit,
    check_plan_consistency,
    find_step,
    missing_items,
    observe,
    render_progress,
)
from studypilot.state import AgentState
from studypilot.trace import Trace


def with_courses(courses=("AI101", "ML201"), student="S001"):
    state, trace = AgentState(goal="plan"), Trace()
    observe(state, "get_student_courses", {"student_id": student}, True, list(courses), "", trace)
    state.student_id, state.courses = student, list(courses)
    return state, trace


def plan_for(student="S001", courses=("AI101",)):
    tasks = tuple(StudyTask("2026-12-10", c, "Prepare and submit", 2.0, "assignment") for c in courses)
    return StudyPlan(student, tasks)


def names(trace, event):
    return [e for e in trace.events if e["event"] == event]


class TestDecomposition(unittest.TestCase):
    def test_no_plan_before_any_observation(self):
        state = AgentState(goal="x")
        self.assertEqual(state.plan, [])
        self.assertIn("no plan yet", render_progress(state))

    def test_plan_is_created_and_expanded_per_course_from_the_observation(self):
        state, trace = with_courses()
        self.assertEqual(
            [s.key for s in state.plan],
            ["courses", "deadlines:AI101", "info:AI101", "deadlines:ML201", "info:ML201", "submit"],
        )
        self.assertEqual(find_step(state, "courses").status, "done")
        self.assertTrue(find_step(state, "deadlines:AI101").required)
        self.assertFalse(find_step(state, "info:AI101").required)
        self.assertEqual(len(names(trace, "plan_created")), 1)
        self.assertEqual(len(names(trace, "plan_expanded")), 1)

    def test_student_without_courses_has_nothing_to_decompose(self):
        state, _ = with_courses(courses=())
        self.assertEqual([s.key for s in state.plan], ["courses", "submit"])
        self.assertEqual(find_step(state, "submit").status, "skipped")
        self.assertIn("no courses", can_submit(state)[0])

    def test_failed_course_lookup_stops_further_steps(self):
        state, trace = AgentState(goal="x"), Trace()
        observe(state, "get_student_courses", {"student_id": "S999"}, False, None, "Student not found", trace)
        self.assertEqual(find_step(state, "courses").status, "failed")
        self.assertEqual(find_step(state, "submit").status, "skipped")
        self.assertEqual(len(names(trace, "replan")), 1)
        self.assertTrue(can_submit(state))

    def test_repeated_course_lookup_does_not_duplicate_steps(self):
        state, trace = with_courses()
        observe(state, "get_student_courses", {"student_id": "S001"}, True, ["AI101", "ML201"], "", trace)
        self.assertEqual(len([s for s in state.plan if s.key == "deadlines:AI101"]), 1)


class TestAdaptation(unittest.TestCase):
    def test_results_mark_steps_done_and_empty_deadlines_are_noted(self):
        state, trace = with_courses(("AI101", "NET401"))
        observe(state, "get_course_deadlines", {"course_id": "AI101"}, True, [{"date": "2026-12-10"}], "", trace)
        observe(state, "get_course_deadlines", {"course_id": "NET401"}, True, [], "", trace)
        self.assertEqual(find_step(state, "deadlines:AI101").status, "done")
        self.assertEqual(find_step(state, "deadlines:NET401").detail, "no deadlines published")

    def test_failure_triggers_a_replan_and_a_later_success_recovers(self):
        state, trace = with_courses()
        observe(state, "get_course_deadlines", {"course_id": "ML201"}, False, None, "service unavailable", trace)
        step = find_step(state, "deadlines:ML201")
        self.assertEqual((step.status, step.detail), ("failed", "service unavailable"))
        self.assertIn("partial", names(trace, "replan")[0]["action"])
        observe(state, "get_course_deadlines", {"course_id": "ML201"}, True, [], "", trace)
        self.assertEqual(find_step(state, "deadlines:ML201").status, "done")

    def test_optional_failure_is_a_softer_replan(self):
        state, trace = with_courses()
        observe(state, "get_course_info", {"course_id": "AI101"}, False, None, "boom", trace)
        self.assertIn("optional", names(trace, "replan")[0]["action"])
        self.assertEqual(missing_items(state), [])  # optional gaps are not "missing data"

    def test_courses_outside_the_students_list_are_ignored(self):
        state, trace = with_courses()
        before = [(s.key, s.status) for s in state.plan]
        observe(state, "get_course_info", {"course_id": "ZZ999"}, True, {}, "", trace)
        self.assertEqual(before, [(s.key, s.status) for s in state.plan])


class TestSubmitGate(unittest.TestCase):
    def test_cannot_submit_before_courses_are_known(self):
        self.assertIn("courses", can_submit(AgentState(goal="x"))[0])

    def test_required_pending_steps_block_but_optional_do_not(self):
        state, trace = with_courses()
        self.assertIn("pending", can_submit(state)[0])
        for course in ("AI101", "ML201"):
            observe(state, "get_course_deadlines", {"course_id": course}, True, [{"date": "2026-12-10"}], "", trace)
        self.assertEqual(can_submit(state), [])  # info steps are still pending, but optional

    def test_failed_required_steps_do_not_block_but_are_reported_as_missing(self):
        state, trace = with_courses()
        observe(state, "get_course_deadlines", {"course_id": "AI101"}, True, [{"date": "2026-12-10"}], "", trace)
        observe(state, "get_course_deadlines", {"course_id": "ML201"}, False, None, "unavailable", trace)
        self.assertEqual(can_submit(state), [])
        self.assertEqual(len(missing_items(state)), 1)
        self.assertIn("ML201", missing_items(state)[0])

    def test_all_deadline_lookups_failing_blocks_submission(self):
        state, trace = with_courses()
        for course in ("AI101", "ML201"):
            observe(state, "get_course_deadlines", {"course_id": course}, False, None, "down", trace)
        self.assertIn("no deadline data", " ".join(can_submit(state)))


class TestConsistency(unittest.TestCase):
    def ready_state(self, ml_ok=True):
        state, trace = with_courses()
        observe(state, "get_course_deadlines", {"course_id": "AI101"}, True, [{"date": "2026-12-10"}], "", trace)
        observe(state, "get_course_deadlines", {"course_id": "ML201"}, ml_ok, [] if ml_ok else None, "" if ml_ok else "down", trace)
        return state

    def test_matching_plan_is_consistent(self):
        self.assertEqual(check_plan_consistency(plan_for(courses=("AI101", "ML201")), self.ready_state()), [])

    def test_plan_for_another_student_is_rejected(self):
        self.assertIn("S002", check_plan_consistency(plan_for("S002"), self.ready_state())[0])

    def test_unknown_course_is_rejected_once(self):
        problems = check_plan_consistency(plan_for(courses=("CS999", "CS999")), self.ready_state())
        self.assertEqual(len(problems), 1)
        self.assertIn("CS999", problems[0])

    def test_tasks_for_a_course_without_verified_data_are_rejected(self):
        problems = check_plan_consistency(plan_for(courses=("ML201",)), self.ready_state(ml_ok=False))
        self.assertIn("no verified data for ML201", problems[0])


class TestRendering(unittest.TestCase):
    def test_progress_shows_status_and_optional_marker(self):
        state, trace = with_courses()
        observe(state, "get_course_deadlines", {"course_id": "AI101"}, False, None, "down", trace)
        text = render_progress(state)
        self.assertIn("[done] Look up the student's courses", text)
        self.assertIn("[failed] Get deadlines for AI101 - down", text)
        self.assertIn("(optional)", text)

    def test_rendered_plan_lists_tasks_and_missing_data(self):
        plan = plan_for(courses=("AI101",))
        text = render_plan(plan, ["Get deadlines for ML201 (down)"])
        self.assertIn("2026-12-10  AI101  2h  [assignment]", text)
        self.assertIn("Not included because the data could not be retrieved", text)
        self.assertNotIn("Not included", render_plan(plan))


if __name__ == "__main__":
    unittest.main()
