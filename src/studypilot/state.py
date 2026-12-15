"""Explicit agent state (A-level requirement).

The state is plain data so it can be inspected, logged, and tested. The agent
loop (weeks 13-14) reads and updates it after every observation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # avoids an import cycle; only needed for type hints
    from .plan import StudyPlan


class Status(str, Enum):
    RUNNING = "running"
    COMPLETED = "completed"  # goal achieved and verified
    PARTIAL = "partial"  # some subtasks done, some failed or missing
    FAILED = "failed"  # goal could not be achieved
    UNVERIFIED = "unverified"  # result produced but not verified


class StopReason(str, Enum):
    GOAL_COMPLETED = "goal_completed"
    NEEDS_INFO = "needs_info"
    TOOL_FAILURE = "tool_failure"
    LLM_FAILURE = "llm_failure"  # model unreachable or unusable after retries
    MAX_STEPS = "max_steps"
    MAX_TOOL_CALLS = "max_tool_calls"
    MAX_RETRIES = "max_retries"
    TOKEN_LIMIT = "token_limit"
    USER_REJECTED = "user_rejected"


@dataclass
class PlanStep:
    description: str
    status: str = "pending"  # pending | done | failed | skipped
    key: str = ""  # e.g. "courses", "deadlines:AI101", "info:AI101", "submit"
    required: bool = True  # optional steps never block submitting the plan
    detail: str = ""  # result or failure reason, shown to the model


@dataclass
class AgentState:
    goal: str
    plan: list[PlanStep] = field(default_factory=list)
    student_id: str | None = None
    courses: list[str] = field(default_factory=list)
    course_info: dict[str, dict] = field(default_factory=dict)
    deadlines: dict[str, list[dict]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    steps: int = 0
    tool_calls: int = 0
    retries: int = 0  # consecutive failed tool calls; reset by any success
    tokens_used: int = 0
    approved_by_user: bool = False
    today: str | None = None  # reference date (YYYY-MM-DD); date rules apply only when it is set
    final_plan: "StudyPlan | None" = None
    pending_question: str | None = None  # set when the agent stops to ask the user
    saved_path: str | None = None  # set after an approved, verified save
    verification: dict | None = None  # coverage of retrieved deadlines by the submitted plan
    untrusted_flags: list[dict] = field(default_factory=list)  # instruction-like text removed from tool output
    status: Status = Status.RUNNING
    stop_reason: StopReason | None = None

    def record_error(self, message: str) -> None:
        self.errors.append(message)

    def finish(self, status: Status, reason: StopReason) -> None:
        self.status = status
        self.stop_reason = reason
