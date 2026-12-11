import unittest

from studypilot.plan import StudyPlan, StudyTask
from studypilot.state import AgentState
from studypilot.verification import verify_plan


def state_with(deadlines, info=None):
    state = AgentState(goal="x")
    state.deadlines = deadlines
    state.course_info = info or {}
    return state


DEADLINES = {
    "AI101": [{"date": "2026-12-10", "title": "Lab", "weight": 0.2}, {"date": "2026-12-15", "title": "Exam", "weight": 0.5}],
    "ML201": [{"date": "2026-12-12", "title": "Assignment", "weight": 0.25}],
}


def plan_of(*tasks):
    return StudyPlan("S001", tuple(StudyTask(d, c, "Do the work", 2.0, k) for d, c, k in tasks))


class TestVerification(unittest.TestCase):
    def test_plan_covering_every_deadline_is_verified(self):
        plan = plan_of(("2026-12-10", "AI101", "assignment"), ("2026-12-12", "ML201", "assignment"), ("2026-12-15", "AI101", "exam"))
        report = verify_plan(plan, state_with(DEADLINES))
        self.assertTrue(report.ok)
        self.assertEqual((report.covered, report.total), (3, 3))

    def test_an_uncovered_deadline_is_named(self):
        plan = plan_of(("2026-12-10", "AI101", "assignment"), ("2026-12-15", "AI101", "exam"))
        report = verify_plan(plan, state_with(DEADLINES))
        self.assertFalse(report.ok)
        self.assertEqual((report.covered, report.total), (2, 3))
        self.assertIn("ML201 'Assignment' is due on 2026-12-12", report.problems[0])

    def test_a_task_on_the_wrong_date_does_not_cover_the_deadline(self):
        plan = plan_of(("2026-12-11", "AI101", "assignment"), ("2026-12-12", "ML201", "assignment"), ("2026-12-15", "AI101", "exam"))
        report = verify_plan(plan, state_with(DEADLINES))
        self.assertTrue(any("2026-12-10" in p for p in report.problems))

    def test_a_task_on_the_right_date_for_another_course_does_not_cover(self):
        plan = plan_of(("2026-12-10", "ML201", "assignment"), ("2026-12-12", "ML201", "assignment"), ("2026-12-15", "AI101", "exam"))
        self.assertFalse(verify_plan(plan, state_with(DEADLINES)).ok)

    def test_an_exam_on_an_unknown_date_is_rejected(self):
        plan = plan_of(("2026-12-10", "AI101", "assignment"), ("2026-12-12", "ML201", "assignment"),
                       ("2026-12-15", "AI101", "exam"), ("2026-12-20", "AI101", "exam"))
        report = verify_plan(plan, state_with(DEADLINES))
        self.assertEqual(len(report.problems), 1)
        self.assertIn("2026-12-20", report.problems[0])

    def test_exam_date_from_course_info_is_accepted(self):
        info = {"AI101": {"exam_date": "2026-12-16"}}
        plan = plan_of(("2026-12-10", "AI101", "assignment"), ("2026-12-12", "ML201", "assignment"),
                       ("2026-12-15", "AI101", "exam"), ("2026-12-16", "AI101", "exam"))
        self.assertTrue(verify_plan(plan, state_with(DEADLINES, info)).ok)

    def test_no_retrieved_deadlines_means_nothing_is_required(self):
        report = verify_plan(plan_of(("2026-12-10", "AI101", "study")), state_with({"NET401": []}))
        self.assertTrue(report.ok)
        self.assertEqual(report.total, 0)

    def test_deadlines_of_courses_that_were_never_retrieved_are_not_required(self):
        only_ai = {"AI101": DEADLINES["AI101"]}
        plan = plan_of(("2026-12-10", "AI101", "assignment"), ("2026-12-15", "AI101", "exam"))
        self.assertTrue(verify_plan(plan, state_with(only_ai)).ok)


if __name__ == "__main__":
    unittest.main()
