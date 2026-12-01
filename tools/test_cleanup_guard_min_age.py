"""Regression tests: invalid min-age must never make a run deletable."""
from __future__ import annotations

import argparse
import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cleanup_guard as guard


class InvalidMinAgeTests(unittest.TestCase):
    def test_decide_fails_closed_for_non_finite_and_negative_thresholds(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "runs").mkdir()
            run = root / "runs" / "43000000001-1"
            run.mkdir()
            (run / "OWNER.txt").write_text("provisioned by agent 11", encoding="utf-8")
            old = time.time() - 60
            os.utime(run, (old, old))
            for value in (float("nan"), float("inf"), float("-inf"), -1, "nan", "inf", "-1"):
                with self.subTest(value=repr(value)):
                    allowed, reason = guard.decide(
                        str(run), requester="agent-11", now=time.time(), min_age=value, root=str(root)
                    )
                    self.assertFalse(allowed)
                    self.assertEqual("invalid-min-age", reason)
                    self.assertTrue(run.exists())

    def test_cli_parser_rejects_non_finite_and_negative_thresholds(self):
        for value in ("nan", "NaN", "inf", "-inf", "-1", "1e309", "not-a-number"):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                guard.parse_min_age(value)
        self.assertEqual(0, guard.parse_min_age("0"))
        self.assertEqual(90, guard.parse_min_age("90"))

    def test_cli_rejects_bad_threshold_before_scanning_any_directory(self):
        with mock.patch.object(guard, "scan", side_effect=AssertionError("scan must not run")):
            for value in ("nan", "inf", "-inf", "-1"):
                with self.subTest(value=value), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as exc:
                        guard.main(["--root", "/tmp/never-scanned", "--min-age", value])
                    self.assertEqual(2, exc.exception.code)

    def test_apply_refuses_symlink_lock_before_any_removal(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            runs = root / "runs"
            locks = root / "locks"
            runs.mkdir(); locks.mkdir()
            target = root / "must-not-change.txt"
            target.write_text("sentinel", encoding="utf-8")
            run = runs / "43000000002-1"
            run.mkdir()
            (run / "OWNER.txt").write_text("provisioned by agent 11", encoding="utf-8")
            old = time.time() - 600 * 60
            os.utime(run, (old, old))
            (locks / "live-tests.lock").symlink_to(target)
            rows = [{"path": str(run), "delete": True, "reason": "own"}]
            with self.assertRaises(guard.CleanupLockError) as exc:
                guard.apply_deletions(rows, root / "journal.json", requester="agent-11",
                                      now=time.time(), min_age=90, root=str(root))
            self.assertEqual("lock-unavailable", exc.exception.code)
            self.assertTrue(run.exists())
            self.assertEqual("sentinel", target.read_text(encoding="utf-8"))

    def test_apply_takes_regular_private_lock_for_delete_transaction(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "runs").mkdir(); (root / "locks").mkdir()
            run = root / "runs" / "43000000003-1"
            run.mkdir()
            (run / "OWNER.txt").write_text("provisioned by agent 11", encoding="utf-8")
            old = time.time() - 600 * 60
            os.utime(run, (old, old))
            rows = [{"path": str(run), "delete": True, "reason": "own"}]
            removed, refused = guard.apply_deletions(rows, root / "journal.json",
                                                      requester="agent-11", now=time.time(),
                                                      min_age=90, root=str(root))
            self.assertEqual(1, len(removed))
            self.assertFalse(refused)
            self.assertFalse(run.exists())
            lock = root / "locks" / "live-tests.lock"
            self.assertTrue(lock.is_file())
            self.assertEqual(0o600, lock.stat().st_mode & 0o777)


if __name__ == "__main__":
    unittest.main()
