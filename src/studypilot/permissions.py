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
from typing import Any


@dataclass(frozen=True)
class ToolPolicy:
    access: str  # "read" or "write"
    requires_approval: bool = False  # write tools need explicit human approval
    description: str = ""


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str = ""


POLICIES: dict[str, ToolPolicy] = {
    "get_student_courses": ToolPolicy("read", False, "read-only: local enrollment data"),
    "get_course_info": ToolPolicy("read", False, "read-only: local course catalogue"),
    "get_course_deadlines": ToolPolicy("read", False, "read-only: local deadline data"),
    # save_study_plan (write, requires approval) is added in week 15 with the approval gate.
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
        return Decision(False, f"tool {tool_name!r} changes data and requires explicit human approval")
    return Decision(True)
