import unittest

from studypilot.permissions import POLICIES, ToolPolicy, check_permission
from studypilot.tools import TOOLS


class TestPermissions(unittest.TestCase):
    def test_read_only_tools_are_allowed(self):
        for name in ("get_student_courses", "get_course_info", "get_course_deadlines"):
            self.assertTrue(check_permission(name).allowed, name)

    def test_unknown_tool_is_denied_by_default(self):
        decision = check_permission("delete_all_files")
        self.assertFalse(decision.allowed)
        self.assertIn("no policy", decision.reason)

    def test_the_write_tool_asks_for_approval_instead_of_being_forbidden(self):
        decision = check_permission("save_study_plan")
        self.assertFalse(decision.allowed)
        self.assertTrue(decision.needs_approval)
        self.assertTrue(check_permission("save_study_plan", approved=True).allowed)

    def test_only_write_tools_with_a_policy_can_ask_for_approval(self):
        for name in ("get_course_info", "delete_all_files", None):
            self.assertFalse(check_permission(name).needs_approval, name)

    def test_the_real_write_policy_has_checks_and_a_summary(self):
        policy = POLICIES["save_study_plan"]
        self.assertEqual((policy.access, policy.requires_approval, policy.finishes_run), ("write", True, True))
        self.assertIsNotNone(policy.precheck)
        self.assertIsNotNone(policy.describe)
        for name in ("get_student_courses", "get_course_info", "get_course_deadlines"):
            self.assertIsNone(POLICIES[name].precheck)

    def test_non_string_tool_names_are_denied(self):
        for bad in (None, 5, ["get_course_info"], {"name": "x"}):
            self.assertFalse(check_permission(bad).allowed, bad)

    def test_write_tool_needs_approval(self):
        policies = {"save": ToolPolicy("write", requires_approval=True)}
        denied = check_permission("save", policies)
        self.assertFalse(denied.allowed)
        self.assertIn("approval", denied.reason)
        self.assertTrue(check_permission("save", policies, approved=True).allowed)

    def test_write_tool_without_approval_requirement_is_allowed(self):
        self.assertTrue(check_permission("note", {"note": ToolPolicy("write", False)}).allowed)

    def test_invalid_policy_is_denied(self):
        self.assertFalse(check_permission("x", {"x": ToolPolicy("root")}).allowed)

    def test_every_registered_tool_has_a_consistent_policy(self):
        for name, spec in TOOLS.items():
            self.assertIn(name, POLICIES, f"{name} has no policy")
            self.assertEqual(spec.read_only, POLICIES[name].access == "read", name)

    def test_no_policy_exists_for_unregistered_tools(self):
        self.assertTrue(set(POLICIES) <= set(TOOLS))


if __name__ == "__main__":
    unittest.main()
