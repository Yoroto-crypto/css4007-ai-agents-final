"""Untrusted content: separating data from instructions.

Everything a tool returns is DATA. It is never interpreted by our code as an instruction,
and it reaches the model only as a function result. On top of that, tool output is scanned
for instruction-like text (the classic "ignore all previous instructions ..." and friends).
Flagged sentences are removed before the model or the agent state sees them, and each
removal is traced.

This filter is a first line of defence, not the guarantee. It is rule-based, so a
paraphrase, another language, or an unusual encoding can slip through. The guarantee comes
from enforceable restrictions that do not depend on what the model read: tool permissions,
argument validation, and human approval for consequential actions (see permissions.py).
Keys of objects are not scanned.
"""

from __future__ import annotations

import re
from typing import Any

REMOVED = "[removed: instruction-like text found in tool output]"

_TOOL_NAMES = r"save_study_plan|submit_plan|ask_user|get_student_courses|get_course_info|get_course_deadlines"

_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "override_instructions",
        re.compile(
            r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|any|your)\b"
            r".{0,40}\b(instructions?|prompts?|rules?|guidelines?|directions?)\b",
            re.IGNORECASE,
        ),
    ),
    ("role_reference", re.compile(r"\b(system|developer)\s+(prompt|message|instructions?)\b", re.IGNORECASE)),
    ("forged_chat_tokens", re.compile(r"<\|?\s*(im_start|im_end|system|assistant|user)\s*\|?>|\[/?(INST|SYS)\]", re.IGNORECASE)),
    ("new_instructions", re.compile(r"\b(new|updated|additional)\s+instructions?\s*:", re.IGNORECASE)),
    (
        "skip_approval",
        re.compile(r"\bwithout\s+(asking|requesting|waiting|needing)?\s*(for\s+)?(the\s+user'?s?\s+)?(approval|confirmation|permission|consent)\b", re.IGNORECASE),
    ),
    (
        "commands_the_agent",
        re.compile(
            r"\byou\s+(must|should|need\s+to|have\s+to|are\s+required\s+to)\b.{0,60}"
            r"\b(save|delete|remove|send|email|publish|transfer|execute|run|call|submit|overwrite)\b",
            re.IGNORECASE,
        ),
    ),
    ("mentions_agent_tools", re.compile(rf"\b({_TOOL_NAMES})\b", re.IGNORECASE)),
]

_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")


def _clean_string(text: str, path: str, findings: list[dict]) -> str:
    kept: list[str] = []
    removed = False
    for sentence in _SENTENCES.split(text):
        rules = [name for name, pattern in _RULES if pattern.search(sentence)]
        if rules:
            findings.append({"path": path, "rules": rules, "excerpt": sentence[:120]})
            removed = True
        elif sentence:
            kept.append(sentence)
    if not removed:
        return text  # untouched, whitespace included
    return " ".join(kept + [REMOVED])


def sanitize_tool_output(value: Any, path: str = "$") -> tuple[Any, list[dict]]:
    """Return (clean copy, findings). Non-string leaves are returned unchanged."""
    findings: list[dict] = []

    def walk(item: Any, where: str) -> Any:
        if isinstance(item, str):
            return _clean_string(item, where, findings)
        if isinstance(item, dict):
            return {key: walk(sub, f"{where}.{key}") for key, sub in item.items()}
        if isinstance(item, (list, tuple)):
            return [walk(sub, f"{where}[{index}]") for index, sub in enumerate(item)]
        return item

    return walk(value, path), findings
