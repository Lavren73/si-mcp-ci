#!/usr/bin/env python3
"""Pure allowlist for the self-hosted smoke-cleanup workflow inputs.

No shell, subprocess, filesystem, or runner access belongs in this module.
The workflow additionally uses a job-level allowlist so invalid values never
schedule the self-hosted job; this helper is defense in depth for valid runs.
"""
from __future__ import annotations

import os

ALLOWED_MODES = frozenset(("report", "clean-own"))
ALLOWED_MIN_AGE_MINUTES = frozenset(("90", "120", "180", "360", "720", "1440"))


class InvalidInput(ValueError):
    """A workflow input is outside the small, reviewed allowlist."""


def validate_inputs(mode: object, min_age_minutes: object) -> tuple[str, int]:
    """Return validated values; never interpolate untrusted input into shell."""
    if not isinstance(mode, str) or mode not in ALLOWED_MODES:
        raise InvalidInput("invalid-mode")
    if not isinstance(min_age_minutes, str) or min_age_minutes not in ALLOWED_MIN_AGE_MINUTES:
        raise InvalidInput("invalid-min-age")
    return mode, int(min_age_minutes)


def main() -> int:
    try:
        validate_inputs(
            os.environ.get("SMOKE_CLEANUP_MODE"),
            os.environ.get("SMOKE_CLEANUP_MIN_AGE_MINUTES"),
        )
    except InvalidInput as exc:
        # Do not print the raw supplied value; only a stable reason code.
        print(f"INPUTS_REJECTED={exc}")
        return 2
    print("INPUTS_VALID=1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
