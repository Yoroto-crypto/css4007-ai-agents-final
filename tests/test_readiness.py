import datetime
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from studypilot.readiness import (
    FINAL_SECTIONS, PROPOSAL_SECTIONS, WEEK_SECTIONS, check_files, check_git, check_hashes,
    check_placeholders, check_secrets, check_sections, run_checks, week_of,
)

HAS_GIT = shutil.which("git") is not None
FAKE_KEY = "AIza" + "X" * 35


def sections(titles, extra=""):
    return "\n".join(f"## {t}\n\nText.\n" for t in titles) + extra


def build_repo(root: Path, weeks=(10, 11), final_hash="a" * 40):
    (root / "reports").mkdir(parents=True)
    (root / "src" / "pkg").mkdir(parents=True)
    (root / "src" / "pkg" / "a.py").write_text("x = 1\n")
    for name, body in {
        "README.md": "# Project\n", ".gitignore": ".env\n.venv/\n", ".env.example": "GEMINI_API_KEY=your-api-key-here\n",
        "requirements.txt": "pytest\n", "pyproject.toml": "[project]\nname='x'\n",
    }.items():
        (root / name).write_text(body)
    reports = root / "reports"
    (reports / "proposal.md").write_text(sections(PROPOSAL_SECTIONS))
    (reports / "paper-selection.md").write_text("# Paper\nTitle and link.\n")
    (reports / "final-report.md").write_text(
        sections(FINAL_SECTIONS).replace("Text.", f"Final commit hash: {final_hash}", 1))
    for week in weeks:
        (reports / f"week-{week}.md").write_text(f"## Week {week} Progress Report\n\n" + sections(WEEK_SECTIONS))
    (reports / "test-results.txt").write_text("258 passed\n")
    (reports / "evaluation-results.md").write_text("# Evaluation\n")


def errors(findings):
    return [f for f in findings if f.level == "ERROR"]


class TestWeekCalendar(unittest.TestCase):
    def test_semester_weeks_use_the_course_timezone(self):
        stamp = lambda s: datetime.datetime.fromisoformat(s)
        self.assertEqual(week_of(stamp("2026-11-02T00:00:00+05:00")), 10)
        self.assertEqual(week_of(stamp("2026-11-08T20:00:00+00:00")), 11)  # already 9 Nov at UTC+5
        self.assertEqual(week_of(stamp("2026-12-22T18:59:00+00:00")), 17)  # 23:59 on 22 Dec at UTC+5
        self.assertIsNone(week_of(stamp("2026-12-22T19:00:00+00:00")))     # after the deadline
        self.assertIsNone(week_of(stamp("2026-10-30T12:00:00+05:00")))     # before the project started


class TestFileChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        build_repo(self.root)

    def test_a_complete_repository_has_no_errors(self):
        findings = run_checks(self.root, week=11, use_git=False)
        self.assertEqual(errors(findings), [])

    def test_missing_files_are_reported(self):
        (self.root / "reports" / "week-11.md").unlink()
        (self.root / "README.md").unlink()
        messages = " ".join(f.message for f in errors(check_files(self.root, 11)))
        self.assertIn("week-11.md", messages)
        self.assertIn("README.md", messages)

    def test_a_missing_section_is_named(self):
        path = self.root / "reports" / "week-10.md"
        path.write_text(path.read_text().replace("## What I Learned", "## Lessons"))
        problem = errors(check_sections(self.root, 11))[0]
        self.assertIn("What I Learned", problem.message)
        self.assertIn("week-10.md", problem.message)

    def test_the_final_report_headings_must_match_the_template(self):
        path = self.root / "reports" / "final-report.md"
        path.write_text(path.read_text().replace("## AI Assistance Disclosure", "## AI use"))
        self.assertIn("AI Assistance Disclosure", errors(check_sections(self.root, 11))[0].message)

    def test_every_kind_of_placeholder_is_caught(self):
        for marker in ("TODO", "<<FILL: hash>>", "<fill in after committing>", "Link: <commit link>", "<hash>"):
            path = self.root / "reports" / "week-11.md"
            original = path.read_text()
            path.write_text(original + f"\n- Commit hash: {marker}\n")
            self.assertTrue(errors(check_placeholders(self.root, 11)), marker)
            path.write_text(original)
        self.assertEqual(errors(check_placeholders(self.root, 11)), [])

    def test_future_weeks_are_not_required(self):
        self.assertEqual(errors(run_checks(self.root, week=10, use_git=False)), [])
        self.assertTrue(errors(check_files(self.root, 12)))  # week-12.md is required when asked for week 12


class TestSecrets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        build_repo(self.root)

    def test_a_key_in_any_file_is_an_error(self):
        (self.root / "src" / "pkg" / "a.py").write_text(f'KEY = "{FAKE_KEY}"\n')
        self.assertIn("src", errors(check_secrets(self.root, False))[0].message.replace("\\", "/"))

    def test_the_example_file_may_only_hold_a_placeholder(self):
        (self.root / ".env.example").write_text(f"GEMINI_API_KEY={'k' * 39}\n")
        self.assertTrue(any(".env.example" in f.message for f in errors(check_secrets(self.root, False))))

    def test_env_must_be_ignored(self):
        (self.root / ".gitignore").write_text(".venv/\n")
        self.assertTrue(any(".gitignore" in f.message for f in errors(check_secrets(self.root, False))))

    def test_private_folders_are_not_scanned_without_git(self):
        (self.root / ".venv").mkdir()
        (self.root / ".venv" / "x.py").write_text(FAKE_KEY)
        (self.root / "logs").mkdir()
        (self.root / "logs" / "trace.jsonl").write_text(FAKE_KEY)
        self.assertEqual(errors(check_secrets(self.root, False)), [])


def git(root, *args, date=None):
    env = dict(os.environ, GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t")
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, env=env, check=True).stdout.strip()


@unittest.skipUnless(HAS_GIT, "git is not installed")
class TestGitChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        build_repo(self.root)
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "first", date="2026-11-04T12:00:00+05:00")
        self.first = git(self.root, "rev-parse", "HEAD")

    def set_final_hash(self, value):
        path = self.root / "reports" / "final-report.md"
        text = path.read_text().replace("a" * 40, value)
        path.write_text(text)

    def test_existing_hashes_pass_and_unknown_ones_fail(self):
        self.set_final_hash(self.first)
        week = self.root / "reports" / "week-10.md"
        week.write_text(week.read_text() + f"\n- Commit hash: {self.first}\n")
        self.assertEqual(errors(check_hashes(self.root, 11, True)), [])
        week.write_text(week.read_text() + "\n- Commit hash: " + "b" * 40 + "\n")
        problem = errors(check_hashes(self.root, 11, True))[0]
        self.assertIn("is not a commit of this repository", problem.message)

    def test_short_hashes_are_resolved_too(self):
        week = self.root / "reports" / "week-10.md"
        week.write_text(week.read_text() + f"\nCommit hash: {self.first[:9]}\n")
        self.set_final_hash(self.first)
        self.assertEqual(errors(check_hashes(self.root, 11, True)), [])

    def test_the_final_hash_must_belong_to_this_branch(self):
        self.set_final_hash(self.first)
        git(self.root, "checkout", "-q", "-b", "other")
        (self.root / "x.txt").write_text("x")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "other work")
        other = git(self.root, "rev-parse", "HEAD")
        git(self.root, "checkout", "-q", "-")  # back to the first branch
        self.set_final_hash(other)
        self.assertTrue(any("not an ancestor" in f.message for f in errors(check_hashes(self.root, 11, True))))

    def test_a_missing_final_hash_line_is_an_error(self):
        path = self.root / "reports" / "final-report.md"
        path.write_text(path.read_text().replace("Final commit hash:", "Hash was:"))
        self.assertTrue(any("no 'Final commit hash:'" in f.message for f in errors(check_hashes(self.root, 11, True))))

    def test_dirty_tree_and_missing_upstream_are_warnings(self):
        (self.root / "new.txt").write_text("x")
        levels = {f.message: f.level for f in check_git(self.root, 10)}
        self.assertEqual(levels["1 uncommitted change(s); commit them before taking the final hash"], "WARN")
        self.assertTrue(any("no upstream" in m for m in levels))

    def test_commits_are_counted_per_semester_week(self):
        git(self.root, "commit", "-q", "--allow-empty", "-m", "w11", date="2026-11-10T12:00:00+05:00")
        found = {f.message.split(":")[0]: f for f in check_git(self.root, 12, today=datetime.date(2026, 11, 30)) if f.check == "activity"}
        self.assertIn("1 commit(s)", found["week 10"].message)
        self.assertIn("1 commit(s)", found["week 11"].message)
        self.assertEqual(found["week 12"].level, "WARN")  # the window has passed with no commit

    def test_weeks_that_have_not_started_are_not_penalized(self):
        found = {f.message.split(":")[0]: f for f in check_git(self.root, 17, today=datetime.date(2026, 11, 5)) if f.check == "activity"}
        self.assertEqual(found["week 11"].level, "OK")
        self.assertIn("not started", found["week 17"].message)

    def test_a_tracked_env_file_is_an_error(self):
        (self.root / ".env").write_text("GEMINI_API_KEY=whatever\n")
        git(self.root, "add", "-f", ".env")
        self.assertTrue(any(".env is tracked" in f.message for f in errors(check_secrets(self.root, True))))


if __name__ == "__main__":
    unittest.main()
