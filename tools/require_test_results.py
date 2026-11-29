#!/usr/bin/env python3
"""Fail closed when a Surefire/Failsafe check produced no executed tests.

The public CI wrapper reads private test reports, so output contains counts and a
verdict only: never report paths, test identifiers, or failure messages.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import xml.etree.ElementTree as ET

REPORT_DIRS = frozenset({"surefire-reports", "failsafe-reports"})


def _local_name(tag: str) -> str:
    """Return an XML local name, also accepting namespaced JUnit documents."""
    return tag.rsplit("}", 1)[-1]


def _integer_attribute(element: ET.Element, name: str) -> int:
    raw = element.attrib.get(name)
    if raw is None:
        raise ValueError("missing count")
    value = int(raw)
    if value < 0:
        raise ValueError("negative count")
    return value


def _suite_counts(element: ET.Element) -> tuple[int, int]:
    """Read (tests, skipped) and reject reports whose counters disagree with cases."""
    tests = _integer_attribute(element, "tests")
    cases = [node for node in element.iter() if _local_name(node.tag) == "testcase"]
    if len(cases) != tests:
        raise ValueError("testcase count does not match suite count")

    skipped_cases = sum(
        any(_local_name(child.tag) == "skipped" for child in case)
        for case in cases
    )
    if "skipped" in element.attrib:
        skipped = _integer_attribute(element, "skipped")
        if skipped != skipped_cases:
            raise ValueError("skipped count does not match cases")
    else:
        skipped = skipped_cases

    if skipped > tests:
        raise ValueError("skipped count exceeds tests")
    return tests, skipped


def _report_counts(path: Path) -> tuple[int, int]:
    root = ET.parse(path).getroot()
    kind = _local_name(root.tag)
    if kind == "testsuite":
        return _suite_counts(root)
    if kind != "testsuites":
        raise ValueError("not a JUnit testsuite document")

    # Aggregate reports normally carry their own counters. If they do not, sum
    # the direct suite children rather than silently treating the aggregate as 0.
    if "tests" in root.attrib:
        return _suite_counts(root)
    suites = [child for child in root if _local_name(child.tag) == "testsuite"]
    if not suites:
        raise ValueError("aggregate has no suite counters")
    totals = [_suite_counts(suite) for suite in suites]
    return sum(tests for tests, _ in totals), sum(skipped for _, skipped in totals)


@dataclass(frozen=True)
class GuardResult:
    reports: int = 0
    invalid_reports: int = 0
    tests: int = 0
    skipped: int = 0

    @property
    def executed(self) -> int:
        return self.tests - self.skipped

    @property
    def verdict(self) -> str:
        if self.reports == 0:
            return "NO_REPORTS"
        if self.invalid_reports:
            return "INVALID_REPORTS"
        if self.executed <= 0:
            return "NO_EXECUTED_TESTS"
        return "HAS_EXECUTED_TESTS"

    @property
    def ok(self) -> bool:
        return self.verdict == "HAS_EXECUTED_TESTS"


def inspect_reports(server_root: str | Path) -> GuardResult:
    """Inspect Surefire/Failsafe XML reports beneath the checked-out server/ directory."""
    root = Path(server_root)
    reports = sorted(
        path
        for path in root.rglob("TEST-*.xml")
        if any(parent.name in REPORT_DIRS for parent in path.parents)
    ) if root.is_dir() else []

    invalid = 0
    tests = 0
    skipped = 0
    resolved_root = root.resolve()
    for path in reports:
        try:
            # Do not follow report symlinks outside the checked-out source tree.
            if path.is_symlink() or not path.is_file():
                raise ValueError("report is not a regular file")
            if resolved_root not in path.resolve().parents:
                raise ValueError("report is outside the source tree")
            report_tests, report_skipped = _report_counts(path)
        except (OSError, ET.ParseError, ValueError, OverflowError):
            invalid += 1
            continue
        tests += report_tests
        skipped += report_skipped

    return GuardResult(
        reports=len(reports),
        invalid_reports=invalid,
        tests=tests,
        skipped=skipped,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server_root", type=Path,
                        help="server/ directory in the checked-out SI-MCP source")
    args = parser.parse_args(argv)

    result = inspect_reports(args.server_root)
    print(f"TEST_RESULT_REPORTS={result.reports}")
    print(f"TEST_RESULT_INVALID_REPORTS={result.invalid_reports}")
    print(f"TEST_RESULT_TESTS={result.tests}")
    print(f"TEST_RESULT_SKIPPED={result.skipped}")
    print(f"TEST_RESULT_EXECUTED={result.executed}")
    print(f"TEST_RESULT_GUARD={result.verdict}")
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
