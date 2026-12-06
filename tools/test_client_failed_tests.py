#!/usr/bin/env python3
"""Tests for the client failed-tests reporter (issue #1308)."""
from __future__ import annotations

import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from client_failed_tests import failed_tests, format_items, main  # noqa: E402

TOOL = pathlib.Path(__file__).resolve().parent / "client_failed_tests.py"

# The red hosted log of run 47553466598 (job 145778180395) reduced to the
# short summary block pytest prints for the two failing tests.
RED_SUMMARY = """
=================================== FAILURES ===================================
________________ PanelUnknownOutcome.test_lost_write_response_does_not_trigger_rollback ________________
tests/test_panel_unknown_outcome.py:140: AssertionError
=========================== short test summary info ============================
FAILED tests/test_panel_unknown_outcome.py::PanelUnknownOutcome::test_lost_write_response_does_not_trigger_rollback - AssertionError: ToolResultUnknown not raised
FAILED tests/test_terminal_offline.py::OfflineTests::test_no_rollback_on_malformed_diagnostics_after_write - AssertionError: ToolResultUnknown not raised
2 failed, 1483 passed, 1 skipped, 262 subtests passed in 155.06s (0:02:35)
"""


class FailedTestsTests(unittest.TestCase):
    def test_names_both_failed_tests_of_the_red_run(self):
        items = failed_tests(RED_SUMMARY)
        self.assertEqual(
            [ident for ident, _ in items],
            [
                "tests/test_panel_unknown_outcome.py::PanelUnknownOutcome::test_lost_write_response_does_not_trigger_rollback",
                "tests/test_terminal_offline.py::OfflineTests::test_no_rollback_on_malformed_diagnostics_after_write",
            ],
        )

    def test_keeps_exception_class_and_drops_assertion_text(self):
        items = failed_tests(RED_SUMMARY)
        self.assertEqual([cls for _, cls in items], ["AssertionError", "AssertionError"])
        self.assertNotIn("not raised", format_items(items))

    def test_ignores_progress_and_summary_lines(self):
        items = failed_tests(RED_SUMMARY)
        for ident, _ in items:
            self.assertTrue(ident.startswith("tests/"))
        self.assertNotIn("2 failed, 1483 passed", format_items(items))

    def test_deduplicates_repeated_summary_lines(self):
        text = RED_SUMMARY + RED_SUMMARY
        self.assertEqual(len(failed_tests(text)), 2)

    def test_collection_error_is_reported(self):
        items = failed_tests(
            "ERROR tests/test_installer.py::TestLaunchOpensWindow::test_x - FileNotFoundError: nope\n"
        )
        self.assertEqual(items, [("tests/test_installer.py::TestLaunchOpensWindow::test_x", "FileNotFoundError")])

    def test_green_log_reports_none(self):
        self.assertEqual(failed_tests("1511 passed, 1 skipped, 273 subtests passed in 170.22s\n"), [])


class MainTests(unittest.TestCase):
    def _run(self, text: str) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            log = pathlib.Path(tmp) / "client-tests.log"
            log.write_text(text, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(TOOL), str(log)],
                capture_output=True,
                text=True,
            )
            return proc.returncode, proc.stdout

    def test_red_log_prints_count_and_identifiers(self):
        code, out = self._run(RED_SUMMARY)
        self.assertEqual(code, 0)
        self.assertIn("CLIENT_TESTS_FAILED_COUNT=2", out)
        self.assertIn("test_lost_write_response_does_not_trigger_rollback", out)
        self.assertIn("test_no_rollback_on_malformed_diagnostics_after_write", out)

    def test_green_log_prints_none(self):
        code, out = self._run("1511 passed, 1 skipped, 273 subtests passed\n")
        self.assertEqual(code, 0)
        self.assertIn("CLIENT_TESTS_FAILED=none", out)

    def test_missing_log_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = pathlib.Path(tmp) / "absent.log"
            code = main([str(missing)])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
