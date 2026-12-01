"""Offline adversarial checks for cleanup-workflow dispatch inputs."""
from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path
import re
import unittest
from unittest import mock

import smoke_cleanup_inputs as inputs

TOOLS = Path(__file__).resolve().parent
WORKFLOW = TOOLS.parent / ".github" / "workflows" / "agent11-smoke-cleanup.yml"


class InputAllowlistTests(unittest.TestCase):
    def test_reviewed_values_are_accepted(self):
        for mode in ("report", "clean-own"):
            for age in ("90", "120", "180", "360", "720", "1440"):
                with self.subTest(mode=mode, age=age):
                    self.assertEqual((mode, int(age)), inputs.validate_inputs(mode, age))

    def test_shell_payload_modes_are_rejected_without_echoing_them(self):
        payloads = (
            'clean-own"; touch /tmp/si-mcp-pwned; echo "',
            'report$(id)',
            "report`id`",
            "clean-own;rm -rf /",
            "report\nclean-own",
            "",
            "CLEAN-OWN",
        )
        for payload in payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(inputs.InvalidInput):
                    inputs.validate_inputs(payload, "90")
                with mock.patch.dict(os.environ, {
                    "SMOKE_CLEANUP_MODE": payload,
                    "SMOKE_CLEANUP_MIN_AGE_MINUTES": "90",
                }), contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(2, inputs.main())
                if payload:
                    self.assertNotIn(payload, out.getvalue())

    def test_age_values_are_exact_choices_and_cannot_disable_freshness(self):
        payloads = (
            "", "0", "89", "-1", "+90", "90.0", "90.5", " 90", "90 ",
            "nan", "NaN", "inf", "-inf", "1e309", "90; touch /tmp/pwned",
            '90"; echo injected; "', "$(id)", "９０",
        )
        for payload in payloads:
            with self.subTest(payload=payload):
                with self.assertRaises(inputs.InvalidInput):
                    inputs.validate_inputs("clean-own", payload)
                with mock.patch.dict(os.environ, {
                    "SMOKE_CLEANUP_MODE": "clean-own",
                    "SMOKE_CLEANUP_MIN_AGE_MINUTES": payload,
                }), contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(2, inputs.main())
                if payload:
                    self.assertNotIn(payload, out.getvalue())


class WorkflowContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_untrusted_inputs_are_not_interpolated_into_run_blocks(self):
        lines = self.text.splitlines()
        in_run = False
        run_indent = -1
        for number, line in enumerate(lines, 1):
            indent = len(line) - len(line.lstrip())
            if re.match(r"^\s*run:\s*\|", line):
                in_run = True
                run_indent = indent
                continue
            if in_run and line.strip() and indent <= run_indent:
                in_run = False
            if in_run:
                with self.subTest(line=number):
                    self.assertNotIn("${{", line, "expression interpolation inside shell run block")

    def test_job_is_gated_before_self_hosted_runner_and_inputs_use_env(self):
        self.assertIn("runs-on: [self-hosted, Linux, X64, si1c]", self.text)
        self.assertIn("contains(fromJSON('[\"report\",\"clean-own\"]'), inputs.mode)", self.text)
        self.assertIn("contains(fromJSON('[\"90\",\"120\",\"180\",\"360\",\"720\",\"1440\"]'), inputs.min_age_minutes)", self.text)
        self.assertIn("SMOKE_CLEANUP_MODE: ${{ inputs.mode }}", self.text)
        self.assertIn("SMOKE_CLEANUP_MIN_AGE_MINUTES: ${{ inputs.min_age_minutes }}", self.text)
        self.assertNotIn("github.event.inputs.", self.text)

    def test_report_mode_does_not_stop_processes_or_apply_deletions(self):
        self.assertIn("if: ${{ env.SMOKE_CLEANUP_MODE == 'clean-own' }}", self.text)
        self.assertIn('if [ "$SMOKE_CLEANUP_MODE" = \'clean-own\' ]; then', self.text)
        self.assertNotIn("consent_from:", self.text)
        self.assertNotIn("--consent-from", self.text)

    def test_checkout_does_not_persist_the_token(self):
        self.assertIn("persist-credentials: false", self.text)

    def test_process_stop_uses_the_shared_nofollow_lock(self):
        self.assertIn('test -d "$BASE" && test ! -L "$BASE" && test -O "$BASE"', self.text)
        self.assertIn('with cleanup_guard.stand_lock(base, timeout=90):', self.text)
        guard_source = (TOOLS / 'cleanup_guard.py').read_text(encoding='utf-8')
        self.assertIn("os.open('live-tests.lock'", guard_source)
        self.assertIn("getattr(os, 'O_NOFOLLOW', 0)", guard_source)
        self.assertIn('with stand_lock(root or RUN_ROOT):', guard_source)

    def test_public_process_report_uses_counts_not_addresses_or_pids(self):
        self.assertIn("'matched_own_process_count':len(targets)", self.text)
        self.assertIn("'remaining_own_process_count':len(remaining)", self.text)
        self.assertNotIn("'raw_proc_address':", self.text)
        self.assertNotIn("'matched_own_processes':targets", self.text)
        self.assertIn('GUARD_SUMMARY=', self.text)
        self.assertIn('GUARD_ACTION_COUNTS=', self.text)
        self.assertIn('FREE_KIB_BEFORE=', self.text)
        self.assertIn('FREE_KIB_AFTER=', self.text)
        self.assertNotIn('df -h "$BASE"', self.text)
        self.assertNotIn('du -sh "$BASE/runs"', self.text)
        self.assertNotIn('secrets.', self.text)


if __name__ == "__main__":
    unittest.main()
