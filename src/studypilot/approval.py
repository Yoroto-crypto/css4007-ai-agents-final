"""Human approval for consequential actions.

A tool whose policy requires approval never runs on the model's say-so. The agent builds an
ApprovalRequest from the VALIDATED arguments, asks an Approver, and executes only on an
explicit yes. Each approval covers one specific call; it is not a standing permission.

The default Approver denies everything, so non-interactive runs can never change anything.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol


@dataclass(frozen=True)
class ApprovalRequest:
    tool: str
    summary: str  # what will happen, in plain words
    args: dict  # the validated arguments
    warnings: tuple[str, ...] = ()


class Approver(Protocol):
    def approve(self, request: ApprovalRequest) -> bool: ...


class DenyAll:
    """Default: no consequential action is ever approved."""

    def approve(self, request: ApprovalRequest) -> bool:
        return False


class ApproveAll:
    """For tests and demonstrations only."""

    def approve(self, request: ApprovalRequest) -> bool:
        return True


class ConsoleApprover:
    """Asks the person at the terminal. Only an explicit "y" or "yes" approves."""

    def __init__(self, ask: Callable[[str], str] = input, show: Callable[[str], None] = print):
        self._ask, self._show = ask, show

    def approve(self, request: ApprovalRequest) -> bool:
        self._show(f"\nApproval needed: {request.summary}")
        for warning in request.warnings:
            self._show(f"  WARNING: {warning}")
        try:
            answer = self._ask("Approve this action? [y/N] ")
        except (EOFError, KeyboardInterrupt):
            return False
        return answer.strip().lower() in ("y", "yes")
