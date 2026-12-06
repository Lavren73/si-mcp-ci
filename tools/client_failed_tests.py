#!/usr/bin/env python3
"""Name the client tests that failed, using the pytest log kept by the hosted gate.

The hosted "Client tests" step redirects pytest output into $RUNNER_TEMP and
prints only the aggregate summary.  A red gate therefore reports "2 failed"
without naming a single test, so every triage has to repeat the whole suite
locally on the exact SHA before anything can be said about the cause.

This helper closes that gap: it extracts the failed test identifiers from the
same log.  Only identifiers and exception class names are printed - no source
lines, no absolute paths, no assertion text - matching the redaction style
already used for the script gates.
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

# pytest -q prints a short summary line per failed test:
#   FAILED tests/test_x.py::Class::test_name - AssertionError: message
#   ERROR  tests/test_x.py::Class::test_name - FileNotFoundError: message
_SUMMARY_LINE = re.compile(
    r"^(?P<kind>FAILED|ERROR)\s+(?P<ident>\S+?)(?:\s+-\s+(?P<rest>.+))?$"
)
_EXCEPTION = re.compile(r"^(?P<cls>[A-Za-z_][A-Za-z0-9_.]*)(?::|$)")


def failed_tests(text: str) -> list[tuple[str, str]]:
    """Return (identifier, exception class) pairs in order of appearance.

    Duplicates are dropped: pytest repeats a summary line when the same test
    is reported by several plugins, and a red gate must not count it twice.
    """
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        match = _SUMMARY_LINE.match(raw.strip())
        if not match:
            continue
        ident = match.group("ident")
        if ident in seen:
            continue
        seen.add(ident)
        rest = (match.group("rest") or "").strip()
        exc_match = _EXCEPTION.match(rest)
        found.append((ident, exc_match.group("cls") if exc_match else ""))
    return found


def format_items(items: list[tuple[str, str]]) -> str:
    """Render the failed tests as `ident(Class)` entries, without messages."""
    return ",".join(f"{ident}({cls})" if cls else ident for ident, cls in items)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("log", type=pathlib.Path)
    parser.add_argument(
        "--max",
        type=int,
        default=20,
        help="how many identifiers to print (default: 20)",
    )
    args = parser.parse_args(argv)

    try:
        text = args.log.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        # Fail closed: the reporter exists to name the red tests, so a log it
        # cannot read is a broken gate, not a quiet success.
        print(f"CLIENT_TESTS_FAILED=unavailable ({exc.__class__.__name__})")
        print("CLIENT_TESTS_FAILED_COUNT=0")
        return 2

    items = failed_tests(text)
    shown = items[: max(args.max, 0)]
    print(f"CLIENT_TESTS_FAILED_COUNT={len(items)}")
    print("CLIENT_TESTS_FAILED=" + (format_items(shown) if shown else "none"))
    if len(items) > len(shown):
        print(f"CLIENT_TESTS_FAILED_TRUNCATED={len(items) - len(shown)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
