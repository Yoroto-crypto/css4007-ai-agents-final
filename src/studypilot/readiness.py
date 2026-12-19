"""Pre-submission check of the repository: python -m studypilot.readiness

Checks what the course asks for, without Node.js (the course's own `npm run` checks need Node 22):

  files       required files and weekly reports exist
  sections    every report has all required sections
  placeholders  no TODO or unfilled marker is left in a report
  secrets     no API key in tracked files; .env is ignored and not tracked
  hashes      every commit hash written in a report exists, and the final hash is part of this branch
  git         clean working tree, everything pushed, and commits per semester week (active-week evidence)

Exit code 1 if any ERROR is found. WARN items need a look but do not block.
"""

from __future__ import annotations

import argparse
import datetime
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

WEEK_WINDOWS = {
    10: ("2026-11-02", "2026-11-08"), 11: ("2026-11-09", "2026-11-15"), 12: ("2026-11-16", "2026-11-22"),
    13: ("2026-11-23", "2026-11-29"), 14: ("2026-11-30", "2026-12-06"), 15: ("2026-12-07", "2026-12-13"),
    16: ("2026-12-14", "2026-12-20"), 17: ("2026-12-21", "2026-12-22"),
}
UTC_PLUS_5 = datetime.timezone(datetime.timedelta(hours=5))  # the course deadline is in Asia/Oral

WEEK_SECTIONS = ["Completed Work", "Important Commits", "Current Functionality", "Problems Encountered",
                 "Solutions", "What I Learned", "Next Week"]
PROPOSAL_SECTIONS = ["Project Title", "Problem Description", "Target Users", "Selected Difficulty",
                     "Expected Functionality", "Proposed Functions", "Proposed Agent Tools", "Model Selection",
                     "Architecture", "Example Requests", "Evaluation Plan", "Weekly Milestones"]
FINAL_SECTIONS = ["Fork URL and Final Commit Hash", "Demonstrated Level and Functionality", "Setup and Execution",
                  "Architecture and Decisions", "Evaluation Results and Limitations", "Tool Selection Evidence (C/A)",
                  "State, Multi-step Trace, and Guardrails (A)", "Research Paper and Presentation (A)",
                  "AI Assistance Disclosure"]

PLACEHOLDERS = [r"\bTODO\b", r"<<\s*FILL", r"<\s*fill in", r"<commit (hash|link)>", r"<hash>", r"<<"]
SECRET_RE = re.compile(r"AIza[0-9A-Za-z_\-]{35}")
HASH_LINE_RE = re.compile(r"(?:commit hash|final commit hash)\s*:\s*`?([0-9a-f]{7,40})\b", re.IGNORECASE)
FULL_HASH_RE = re.compile(r"\b[0-9a-f]{40}\b")
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "logs", "output", "__pycache__", ".pytest_cache", "studypilot.egg-info"}


@dataclass
class Finding:
    level: str  # OK | WARN | ERROR
    check: str
    message: str


def week_of(moment: datetime.datetime) -> int | None:
    """Semester week (10-17) of a timestamp, using the course's UTC+05:00 calendar."""
    day = moment.astimezone(UTC_PLUS_5).date().isoformat()
    for week, (start, end) in WEEK_WINDOWS.items():
        if start <= day <= end:
            return week
    return None


def _git(root: Path, *args: str) -> subprocess.CompletedProcess | None:
    if not shutil.which("git"):
        return None
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def _is_repo(root: Path) -> bool:
    result = _git(root, "rev-parse", "--is-inside-work-tree")
    return bool(result and result.returncode == 0 and result.stdout.strip() == "true")


def _report_files(root: Path, week: int) -> list[Path]:
    names = ["proposal.md", "paper-selection.md", "final-report.md"] + [f"week-{n}.md" for n in range(10, week + 1)]
    return [root / "reports" / name for name in names]


def _has_heading(text: str, title: str) -> bool:
    return re.search(rf"^#{{1,6}}\s*{re.escape(title)}\s*$", text, re.MULTILINE | re.IGNORECASE) is not None


def check_files(root: Path, week: int) -> list[Finding]:
    findings = []
    required = ["README.md", ".gitignore", ".env.example", "requirements.txt", "pyproject.toml"]
    required += [str(p.relative_to(root)) for p in _report_files(root, week)]
    required += ["reports/test-results.txt", "reports/evaluation-results.md"]
    for name in required:
        if (root / name).is_file():
            findings.append(Finding("OK", "files", f"{name} exists"))
        else:
            findings.append(Finding("ERROR", "files", f"{name} is missing"))
    if not list((root / "src").rglob("*.py")) if (root / "src").is_dir() else True:
        findings.append(Finding("ERROR", "files", "no Python source found under src/"))
    return findings


def check_sections(root: Path, week: int) -> list[Finding]:
    findings = []
    for path in _report_files(root, week):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        name = path.name
        if name == "proposal.md":
            wanted = PROPOSAL_SECTIONS
        elif name == "final-report.md":
            wanted = FINAL_SECTIONS
        elif name.startswith("week-"):
            wanted = WEEK_SECTIONS
        else:
            continue
        missing = [s for s in wanted if not _has_heading(text, s)]
        if missing:
            findings.append(Finding("ERROR", "sections", f"{name} lacks section(s): {', '.join(missing)}"))
        else:
            findings.append(Finding("OK", "sections", f"{name} has all required sections"))
    return findings


def check_placeholders(root: Path, week: int) -> list[Finding]:
    findings = []
    for path in _report_files(root, week):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        hits = []
        for number, line in enumerate(text.splitlines(), 1):
            if any(re.search(pattern, line, re.IGNORECASE) for pattern in PLACEHOLDERS):
                hits.append(number)
        if hits:
            findings.append(Finding("ERROR", "placeholders", f"{path.name}: unfilled placeholder on line(s) {', '.join(map(str, hits[:8]))}"))
        else:
            findings.append(Finding("OK", "placeholders", f"{path.name}: no placeholders"))
    return findings


def _tracked_or_walk(root: Path, use_git: bool) -> list[Path]:
    if use_git and _is_repo(root):
        result = _git(root, "ls-files")
        if result and result.returncode == 0:
            return [root / line for line in result.stdout.splitlines() if (root / line).is_file()]
    return [p for p in root.rglob("*") if p.is_file() and not (set(p.relative_to(root).parts) & SKIP_DIRS)]


def check_secrets(root: Path, use_git: bool) -> list[Finding]:
    findings = []
    leaked = []
    for path in _tracked_or_walk(root, use_git):
        if path.stat().st_size > 2_000_000:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if SECRET_RE.search(text):
            leaked.append(str(path.relative_to(root)))
    if leaked:
        findings.append(Finding("ERROR", "secrets", f"an API key pattern was found in: {', '.join(leaked)}"))
    else:
        findings.append(Finding("OK", "secrets", "no API key pattern in tracked files"))

    gitignore = root / ".gitignore"
    lines = [l.strip() for l in gitignore.read_text(encoding="utf-8").splitlines()] if gitignore.is_file() else []
    if ".env" in lines:
        findings.append(Finding("OK", "secrets", ".env is listed in .gitignore"))
    else:
        findings.append(Finding("ERROR", "secrets", ".env is not listed in .gitignore"))
    if use_git and _is_repo(root):
        tracked = (_git(root, "ls-files", ".env").stdout or "").strip()
        if tracked:
            findings.append(Finding("ERROR", "secrets", ".env is tracked by git: remove it from the repository and revoke the key"))
        else:
            findings.append(Finding("OK", "secrets", ".env is not tracked"))
    example = root / ".env.example"
    if example.is_file():
        for line in example.read_text(encoding="utf-8").splitlines():
            if line.startswith("GEMINI_API_KEY="):
                value = line.split("=", 1)[1].strip()
                if value and "your" not in value.lower() and len(value) >= 20:
                    findings.append(Finding("ERROR", "secrets", ".env.example contains what looks like a real key"))
    return findings


def check_hashes(root: Path, week: int, use_git: bool) -> list[Finding]:
    if not (use_git and _is_repo(root)):
        return [Finding("WARN", "hashes", "not a git repository (or git missing): hashes were not verified")]
    findings = []
    seen: dict[str, set[str]] = {}
    for path in _report_files(root, week):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for value in set(HASH_LINE_RE.findall(text)) | set(FULL_HASH_RE.findall(text)):
            seen.setdefault(value, set()).add(path.name)
    for value, files in sorted(seen.items()):
        result = _git(root, "rev-parse", "--verify", "--quiet", f"{value}^{{commit}}")
        where = ", ".join(sorted(files))
        if result and result.returncode == 0:
            findings.append(Finding("OK", "hashes", f"{value[:12]} exists ({where})"))
        else:
            findings.append(Finding("ERROR", "hashes", f"{value} (in {where}) is not a commit of this repository; it may predate a history rewrite or contain a typo"))
    final = root / "reports" / "final-report.md"
    if final.is_file():
        match = HASH_LINE_RE.search(final.read_text(encoding="utf-8", errors="replace"))
        if not match:
            findings.append(Finding("ERROR", "hashes", "final-report.md has no 'Final commit hash:' line with a hash"))
        else:
            ancestor = _git(root, "merge-base", "--is-ancestor", match.group(1), "HEAD")
            if ancestor and ancestor.returncode == 0:
                findings.append(Finding("OK", "hashes", "the final commit hash is part of the current branch"))
            else:
                findings.append(Finding("ERROR", "hashes", "the final commit hash is not an ancestor of HEAD"))
    return findings


def check_git(root: Path, week: int, today: datetime.date | None = None) -> list[Finding]:
    if not _is_repo(root):
        return [Finding("WARN", "git", "not a git repository (or git missing): git checks skipped")]
    findings = []
    status = _git(root, "status", "--porcelain")
    changes = [l for l in (status.stdout if status else "").splitlines() if l.strip()]
    if changes:
        findings.append(Finding("WARN", "git", f"{len(changes)} uncommitted change(s); commit them before taking the final hash"))
    else:
        findings.append(Finding("OK", "git", "working tree is clean"))

    upstream = _git(root, "rev-parse", "--verify", "--quiet", "@{u}")
    if not upstream or upstream.returncode != 0:
        findings.append(Finding("WARN", "git", "no upstream branch is configured: is the work pushed?"))
    else:
        ahead = _git(root, "rev-list", "--count", "@{u}..HEAD")
        count = int((ahead.stdout or "0").strip() or 0) if ahead else 0
        findings.append(Finding("ERROR" if count else "OK", "git",
                                f"{count} commit(s) not pushed yet" if count else "everything is pushed"))

    log = _git(root, "log", "--format=%aI")
    per_week: dict[int, int] = {}
    for stamp in (log.stdout.split() if log else []):
        week_number = week_of(datetime.datetime.fromisoformat(stamp))
        if week_number:
            per_week[week_number] = per_week.get(week_number, 0) + 1
    today = today or datetime.datetime.now(UTC_PLUS_5).date()
    for number in range(10, week + 1):
        start, _ = WEEK_WINDOWS[number]
        count = per_week.get(number, 0)
        if datetime.date.fromisoformat(start) > today:
            findings.append(Finding("OK", "activity", f"week {number}: not started yet"))
        elif count:
            findings.append(Finding("OK", "activity", f"week {number}: {count} commit(s) dated in the window (the professor judges whether they are meaningful)"))
        else:
            findings.append(Finding("WARN", "activity", f"week {number}: no commit dated in the window, so no evidence of an active week"))
    return findings


def run_checks(root: Path, week: int = 17, use_git: bool = True, today: datetime.date | None = None) -> list[Finding]:
    findings = check_files(root, week) + check_sections(root, week) + check_placeholders(root, week)
    findings += check_secrets(root, use_git) + check_hashes(root, week, use_git)
    findings += check_git(root, week, today) if use_git else [Finding("WARN", "git", "git checks were switched off")]
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="studypilot.readiness", description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", default=".", help="repository root (default: current folder)")
    parser.add_argument("--week", type=int, default=17, choices=range(10, 18), metavar="10-17",
                        help="reports are required through this semester week (default 17)")
    parser.add_argument("--no-git", action="store_true", help="skip git checks")
    parser.add_argument("--quiet", action="store_true", help="show only warnings and errors")
    args = parser.parse_args(argv)

    findings = run_checks(Path(args.root).resolve(), args.week, use_git=not args.no_git)
    for finding in findings:
        if args.quiet and finding.level == "OK":
            continue
        print(f"[{finding.level:<5}] {finding.check:<12} {finding.message}")
    errors = sum(f.level == "ERROR" for f in findings)
    warnings = sum(f.level == "WARN" for f in findings)
    print(f"\n{errors} error(s), {warnings} warning(s), {sum(f.level == 'OK' for f in findings)} ok")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
