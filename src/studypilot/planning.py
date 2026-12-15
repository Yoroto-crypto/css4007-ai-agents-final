"""Conditional task decomposition and plan tracking.

The plan is not written up front. It is derived from observations:

  1. When the student's courses are known, the plan is created and expanded with one
     "get deadlines" step (required) and one "get information" step (optional) per course.
  2. Each tool result marks its step done or failed.
  3. A failure is an adaptation point (a "replan" event): the run continues with the
     remaining courses, and the final plan is reported as PARTIAL instead of pretending.
  4. A plan may only be submitted when every required step is done or failed, and a plan
     may not contain tasks for courses whose data could not be retrieved.

The tracker lives in AgentState.plan and is shown to the model on every step. The checks
here run in application code; the model cannot skip them by ignoring the progress text.
"""

from __future__ import annotations

from typing import Any

from .errors import ValidationError
from .plan import StudyPlan, parse_plan
from .state import AgentState, PlanStep
from .tools import _output_dir
from .trace import Trace
from .verification import verify_plan

_COURSE_STEP_PREFIX = {"get_course_deadlines": "deadlines", "get_course_info": "info"}


def find_step(state: AgentState, key: str) -> PlanStep | None:
    return next((s for s in state.plan if s.key == key), None)


def _ensure_plan(state: AgentState, trace: Trace) -> None:
    if state.plan:
        return
    state.plan = [
        PlanStep("Look up the student's courses", key="courses"),
        PlanStep("Submit the study plan (submit_plan)", key="submit"),
    ]
    trace.log("plan_created", steps=[s.key for s in state.plan])


def _set(state: AgentState, key: str, status: str, detail: str, trace: Trace) -> None:
    step = find_step(state, key)
    if step is None:
        return
    step.status, step.detail = status, detail
    trace.log("plan_update", key=key, status=status, detail=detail)


def observe(state: AgentState, tool: str, args: dict, ok: bool, data: Any, error: str, trace: Trace) -> None:
    """Update the plan after a tool call that passed permission and validation checks."""
    if tool == "get_student_courses":
        _ensure_plan(state, trace)
        submit = find_step(state, "submit")
        if ok and isinstance(data, list):
            _set(state, "courses", "done", f"{len(data)} course(s)", trace)
            known = {s.key for s in state.plan}
            added: list[PlanStep] = []
            for course in data:
                for key, text, required in (
                    (f"deadlines:{course}", f"Get deadlines for {course}", True),
                    (f"info:{course}", f"Get information for {course}", False),
                ):
                    if key not in known:
                        added.append(PlanStep(text, key=key, required=required))
            position = state.plan.index(submit)
            state.plan[position:position] = added
            trace.log("plan_expanded", added=[s.key for s in added])
            if not data and submit:
                submit.status, submit.detail = "skipped", "the student has no courses"
        else:
            _set(state, "courses", "failed", error, trace)
            if submit:
                submit.status, submit.detail = "skipped", "no verified data"
            trace.log(
                "replan", step="courses", reason=error,
                action="no further data steps are possible; report the problem or ask the user",
            )
        return

    prefix = _COURSE_STEP_PREFIX.get(tool)
    if prefix is None:
        return
    key = f"{prefix}:{args.get('course_id')}"
    step = find_step(state, key)
    if step is None:  # a course outside the student's list is not part of the plan
        return
    if ok:
        note = "no deadlines published" if prefix == "deadlines" and data == [] else ""
        _set(state, key, "done", note, trace)
    else:
        _set(state, key, "failed", error, trace)
        action = (
            "continue with the remaining courses; the result will be reported as partial"
            if step.required
            else "optional information is missing; continue"
        )
        trace.log("replan", step=key, reason=error, action=action)


def can_submit(state: AgentState) -> list[str]:
    """Reasons why the plan cannot be submitted yet (empty list means it can)."""
    courses = find_step(state, "courses")
    if courses is None or courses.status != "done":
        return ["the student's courses have not been retrieved yet"]
    problems: list[str] = []
    if not state.courses:
        problems.append("the student has no courses, so there is nothing to plan")
    pending = [
        s.description for s in state.plan
        if s.required and s.status == "pending" and s.key not in ("courses", "submit")
    ]
    if pending:
        problems.append("required steps are still pending: " + "; ".join(pending))
    deadline_steps = [s for s in state.plan if s.key.startswith("deadlines:")]
    if deadline_steps and all(s.status == "failed" for s in deadline_steps):
        problems.append("no deadline data could be retrieved for any course")
    return problems


def missing_items(state: AgentState) -> list[str]:
    """Required data that could not be retrieved, for reporting a partial result."""
    return [
        f"{s.description} ({s.detail or 'failed'})"
        for s in state.plan
        if s.required and s.status == "failed" and s.key not in ("courses", "submit")
    ]


def unavailable_courses(state: AgentState) -> set[str]:
    return {s.key.split(":", 1)[1] for s in state.plan if s.key.startswith("deadlines:") and s.status == "failed"}


def check_plan_consistency(plan: StudyPlan, state: AgentState) -> list[str]:
    """Compare a structurally valid plan with what the agent actually retrieved."""
    problems: list[str] = []
    if state.student_id and plan.student_id != state.student_id:
        problems.append(f"the plan is for {plan.student_id} but the retrieved data belongs to {state.student_id}")
    unavailable = unavailable_courses(state)
    reported: set[str] = set()
    for index, task in enumerate(plan.tasks):
        if state.today and task.date < state.today:
            problems.append(f"plan.tasks[{index}]: {task.date} is before today ({state.today}); plan only today or later")
        if task.course_id in reported:
            continue
        if task.course_id not in state.courses:
            problems.append(f"plan.tasks[{index}]: {task.course_id} is not one of the student's retrieved courses")
            reported.add(task.course_id)
        elif task.course_id in unavailable:
            problems.append(
                f"plan.tasks[{index}]: no verified data for {task.course_id} (its deadlines could not be "
                "retrieved); remove its tasks and mention the gap in notes"
            )
            reported.add(task.course_id)
    return problems


def render_progress(state: AgentState) -> str:
    if not state.plan:
        return "Plan progress: no plan yet. It is created once the student's courses are known."
    lines = ["Plan progress (maintained by the system):"]
    for step in state.plan:
        label = f"[{step.status}]" + ("" if step.required else " (optional)")
        suffix = f" - {step.detail}" if step.detail else ""
        lines.append(f"- {label} {step.description}{suffix}")
    return "\n".join(lines)


def check_submission(args: Any, state: AgentState) -> StudyPlan:
    """All gates a plan must pass before it is delivered or saved.

    1. progress: required steps are done or failed
    2. structure: schema, ranges, dates, chronological order (parse_plan)
    3. consistency: right student, only retrieved courses, no course without verified data
    4. verification: every retrieved deadline is covered, exam dates match the tool data
    Raises ValidationError listing every problem, so the model can correct the plan.
    """
    blockers = can_submit(state)
    if blockers:
        raise ValidationError(["cannot submit yet: " + b for b in blockers])
    plan = parse_plan(args if isinstance(args, dict) else {})
    report = verify_plan(plan, state)
    problems = check_plan_consistency(plan, state) + report.problems
    if problems:
        raise ValidationError(problems)
    state.verification = {"covered": report.covered, "total": report.total, "already_passed": report.already_passed}
    return plan


def plan_precheck(args: dict, state: AgentState) -> list[str]:
    """Problems that must be fixed BEFORE a human is asked to approve saving the plan."""
    try:
        check_submission(args, state)
    except ValidationError as exc:
        return exc.problems
    return []


def describe_save(args: dict) -> str:
    tasks = args.get("tasks", [])
    hours = sum(task.get("hours", 0) for task in tasks if isinstance(task, dict))
    student = args.get("student_id")
    return (
        f"Save the study plan for {student} ({len(tasks)} tasks, {hours:g} hours in total) to "
        f"{_output_dir() / f'study_plan_{student}.json'}"
    )
