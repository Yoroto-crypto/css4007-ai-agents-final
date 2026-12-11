import unittest

from studypilot.approval import ApprovalRequest, ApproveAll, ConsoleApprover, DenyAll

REQUEST = ApprovalRequest("save_study_plan", "Save the plan for S001", {"student_id": "S001"}, ("check this",))


class TestApprovers(unittest.TestCase):
    def test_default_approver_denies_and_test_approver_approves(self):
        self.assertFalse(DenyAll().approve(REQUEST))
        self.assertTrue(ApproveAll().approve(REQUEST))

    def console(self, answer, shown=None):
        def ask(prompt):
            if isinstance(answer, BaseException):
                raise answer
            return answer
        return ConsoleApprover(ask=ask, show=(shown.append if shown is not None else lambda _: None))

    def test_only_an_explicit_yes_approves(self):
        for yes in ("y", "Y", "yes", "YES", "  yes  "):
            self.assertTrue(self.console(yes).approve(REQUEST), yes)
        for no in ("", "n", "no", "maybe", "yep", "ok", "sure", "yes please"):
            self.assertFalse(self.console(no).approve(REQUEST), no)

    def test_end_of_input_and_interrupt_mean_no(self):
        self.assertFalse(self.console(EOFError()).approve(REQUEST))
        self.assertFalse(self.console(KeyboardInterrupt()).approve(REQUEST))

    def test_summary_and_warnings_are_shown_to_the_person(self):
        shown = []
        self.console("n", shown).approve(REQUEST)
        text = "\n".join(shown)
        self.assertIn("Save the plan for S001", text)
        self.assertIn("WARNING: check this", text)


if __name__ == "__main__":
    unittest.main()
