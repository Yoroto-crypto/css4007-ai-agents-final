"""Output verification: does the plan match the data the agent actually retrieved?

Structure checks (plan.py) say the plan is well-formed. These checks compare it with the
tool results stored in the agent state, so a result is only called completed when:

  - every retrieved deadline has a task for that course on its due date, and
  - every task of kind "exam" falls on a date the tools actually returned for that course.

When the state has a reference date (today), deadlines before it cannot be planned: they are
not required, and the answer lists them as already passed.

Deadlines of courses whose lookup failed are not in the state, so they cannot be required;
such gaps are reported separately as missing data (a partial result).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .dates import is_iso_date
from .plan import StudyPlan, collect_deadlines
from .state import AgentState


@dataclass
class VerificationReport:
    covered: int
    total: int
    problems: list[str] = field(default_factory=list)
    already_passed: list[str] = field(default_factory=list)  # deadlines before today: not planned

    @property
    def ok(self) -> bool:
        return not self.problems


def _known_dates(state: AgentState) -> dict[str, set[str]]:
    known: dict[str, set[str]] = {}
    for course, items in state.deadlines.items():
        known.setdefault(course, set()).update(
            item["date"] for item in items if isinstance(item, dict) and is_iso_date(item.get("date"))
        )
    for course, info in state.course_info.items():
        if isinstance(info, dict) and is_iso_date(info.get("exam_date")):
            known.setdefault(course, set()).add(info["exam_date"])
    return known


def verify_plan(plan: StudyPlan, state: AgentState) -> VerificationReport:
    every = collect_deadlines(state.deadlines)
    today = state.today
    required = [d for d in every if not today or d["date"] >= today]
    passed = [
        f"{d['course_id']} '{d.get('title', 'deadline')}' ({d['date']})" for d in every if today and d["date"] < today
    ]
    scheduled = {(task.course_id, task.date) for task in plan.tasks}
    problems: list[str] = []
    covered = 0
    for deadline in required:
        if (deadline["course_id"], deadline["date"]) in scheduled:
            covered += 1
        else:
            title = deadline.get("title", "deadline")
            problems.append(
                f"deadline not covered: {deadline['course_id']} '{title}' is due on {deadline['date']}, "
                "but the plan has no task for that course on that date"
            )
    known = _known_dates(state)
    for index, task in enumerate(plan.tasks):
        if task.kind == "exam" and task.date not in known.get(task.course_id, set()):
            problems.append(
                f"plan.tasks[{index}]: exam for {task.course_id} on {task.date} does not match any date "
                "returned by the tools"
            )
    return VerificationReport(covered=covered, total=len(required), problems=problems, already_passed=passed)
