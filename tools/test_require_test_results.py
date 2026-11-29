import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from require_test_results import inspect_reports, main


class RequireTestResultsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "server"

    def write_report(self, xml, name="TEST-sample.xml", report_dir="surefire-reports"):
        path = self.root / "module" / "target" / report_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(xml, encoding="utf-8")
        return path

    def test_nonzero_executed_tests_pass(self):
        self.write_report(
            '<testsuite tests="3" failures="1" errors="0" skipped="1">'
            '<testcase name="passed"/><testcase name="failed">'
            '<failure/></testcase><testcase name="skipped"><skipped/></testcase>'
            '</testsuite>'
        )

        result = inspect_reports(self.root)

        self.assertTrue(result.ok)
        self.assertEqual((result.reports, result.tests, result.skipped, result.executed),
                         (1, 3, 1, 2))

    def test_zero_tests_fails_even_if_xml_file_exists(self):
        self.write_report('<testsuite tests="0" failures="0" errors="0" skipped="0"/>')

        result = inspect_reports(self.root)

        self.assertFalse(result.ok)
        self.assertEqual(result.verdict, "NO_EXECUTED_TESTS")
        self.assertEqual(result.reports, 1)

    def test_all_skipped_is_not_a_test_result(self):
        self.write_report(
            '<testsuite tests="2" failures="0" errors="0" skipped="2">'
            '<testcase name="one"><skipped/></testcase>'
            '<testcase name="two"><skipped/></testcase>'
            '</testsuite>'
        )

        result = inspect_reports(self.root)

        self.assertEqual(result.executed, 0)
        self.assertEqual(result.verdict, "NO_EXECUTED_TESTS")

    def test_missing_reports_fail_closed(self):
        result = inspect_reports(self.root)
        self.assertEqual(result.verdict, "NO_REPORTS")
        self.assertFalse(result.ok)

    def test_malformed_report_fails_even_beside_a_valid_report(self):
        self.write_report('<testsuite tests="1"><testcase name="ok"/></testsuite>')
        self.write_report('<testsuite tests="2">', name="TEST-broken.xml")

        result = inspect_reports(self.root)

        self.assertEqual(result.invalid_reports, 1)
        self.assertEqual(result.verdict, "INVALID_REPORTS")
        self.assertFalse(result.ok)

    def test_inconsistent_report_counts_fail_closed(self):
        self.write_report(
            '<testsuite tests="2" skipped="0">'
            '<testcase name="only-one"/>'
            '</testsuite>'
        )

        result = inspect_reports(self.root)

        self.assertEqual(result.invalid_reports, 1)
        self.assertFalse(result.ok)

    def test_sums_surefire_and_failsafe_results(self):
        self.write_report(
            '<testsuite tests="1" skipped="0"><testcase name="unit"/></testsuite>',
            report_dir="surefire-reports",
        )
        self.write_report(
            '<testsuite tests="1" skipped="0"><testcase name="integration"/></testsuite>',
            name="TEST-integration.xml",
            report_dir="failsafe-reports",
        )

        result = inspect_reports(self.root)

        self.assertTrue(result.ok)
        self.assertEqual((result.reports, result.tests, result.executed), (2, 2, 2))

    def test_cli_returns_failure_for_zero_tests_without_private_details(self):
        self.write_report('<testsuite tests="0" skipped="0"/>')
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            rc = main([str(self.root)])

        self.assertEqual(rc, 1)
        self.assertIn("TEST_RESULT_GUARD=NO_EXECUTED_TESTS", output.getvalue())
        self.assertNotIn("sample", output.getvalue())
        self.assertNotIn(str(self.root), output.getvalue())


if __name__ == "__main__":
    unittest.main()
