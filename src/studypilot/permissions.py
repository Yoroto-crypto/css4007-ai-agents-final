"""Tool permission policy, enforced in application code.

Every tool has an explicit policy: what kind of access it has and whether a human
must approve each use. The default is DENY: a tool without a policy cannot run, even
if the model asks for it and even if the tool exists in the registry.

The checks here never depend on the prompt. A model that has been manipulated (for
example by instructions hidden in a document) can only *propose* calls; this module
decides whether a proposal may execute.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

from .planning import describe_save, plan_precheck

if TYPE_CHECKING:
    from .state import AgentState


@dataclass(frozen=True)
class ToolPolicy:
    access: str  # "read" or "write"
    requires_approval: bool = False  # write tools need explicit human approval
    description: str = ""
    # Problems that must be fixed before a human is asked to approve (never ask about a bad call).
    precheck: Callable[[dict, "AgentState"], list[str]] | None = None
    describe: Callable[[dict], str] | None = None  # plain-words summary shown with the approval request
    finishes_run: bool = False  # a successful call completes the task


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str = ""
    needs_approval: bool = False  # not allowed yet, but a human may approve this specific call


POLICIES: dict[str, ToolPolicy] = {
    "get_student_courses": ToolPolicy("read", False, "read-only: local enrollment data"),
    "get_course_info": ToolPolicy("read", False, "read-only: local course catalogue"),
    "get_course_deadlines": ToolPolicy("read", False, "read-only: local deadline data"),
    "save_study_plan": ToolPolicy(
        "write",
        requires_approval=True,
        description="writes one JSON file inside OUTPUT_DIR; every call needs the user's approval",
        precheck=plan_precheck,
        describe=describe_save,
        finishes_run=True,
    ),
}


def check_permission(
    tool_name: Any, policies: dict[str, ToolPolicy] | None = None, *, approved: bool = False
) -> Decision:
    """Decide whether a proposed tool call may run. Default deny."""
    policies = POLICIES if policies is None else policies
    policy = policies.get(tool_name) if isinstance(tool_name, str) else None
    if policy is None:
        return Decision(False, f"tool {tool_name!r} is not permitted (no policy defined)")
    if policy.access not in ("read", "write"):
        return Decision(False, f"tool {tool_name!r} has an invalid policy")
    if policy.access == "write" and policy.requires_approval and not approved:
        return Decision(False, f"tool {tool_name!r} changes data and requires explicit human approval", needs_approval=True)
    return Decision(True)
