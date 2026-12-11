import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from studypilot.errors import ValidationError
from studypilot.tools import save_study_plan
from studypilot.validation import validate_tool_args

TASKS = [
    {"date": "2026-12-10", "course_id": "AI101", "task": "Submit the lab report", "hours": 3, "kind": "assignment"},
    {"date": "2026-12-15", "course_id": "AI101", "task": "Sit the final exam", "hours": 2, "kind": "exam"},
]


class TestSaveTool(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "output"  # does not exist yet
        patcher = mock.patch.dict(os.environ, {"OUTPUT_DIR": str(self.out)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_saves_reads_back_and_reports_the_verified_file(self):
        result = save_study_plan("S001", TASKS, "Draft")
        self.assertEqual((result["saved"], result["verified"], result["tasks"]), (True, True, 2))
        path = Path(result["path"])
        self.assertEqual(path, self.out / "study_plan_S001.json")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["student_id"], "S001")
        self.assertEqual(len(data["tasks"]), 2)
        self.assertEqual(data["notes"], "Draft")
        self.assertEqual([p.name for p in self.out.iterdir()], ["study_plan_S001.json"])  # no temp file left

    def test_a_second_save_replaces_the_file(self):
        save_study_plan("S001", TASKS)
        save_study_plan("S001", TASKS[:1])
        data = json.loads((self.out / "study_plan_S001.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data["tasks"]), 1)

    def test_invalid_student_ids_cannot_steer_the_path(self):
        for bad in ["../S001", "S001/../../x", "..", "s001", "", None, 5]:
            self.assertIn("error", save_study_plan(bad, TASKS), bad)
        self.assertFalse(self.out.exists())  # nothing was written anywhere

    def test_an_invalid_plan_writes_nothing(self):
        bad = [dict(TASKS[0], date="2026-02-30")]
        self.assertIn("Invalid plan", save_study_plan("S001", bad)["error"])
        self.assertFalse(self.out.exists())

    def test_a_mismatch_after_writing_is_reported_as_failure(self):
        with mock.patch("studypilot.tools.json.loads", return_value={"other": 1}):
            self.assertIn("does not match", save_study_plan("S001", TASKS)["error"])

    def test_the_model_cannot_supply_a_path_argument(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_tool_args("save_study_plan", {"student_id": "S001", "tasks": TASKS, "path": "/etc/passwd"})
        self.assertTrue(any("unexpected property 'path'" in p for p in ctx.exception.problems))


if __name__ == "__main__":
    unittest.main()
