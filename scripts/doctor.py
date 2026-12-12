#!/usr/bin/env python3
"""Run the same doctor checks as `vi-agent doctor`."""

from __future__ import annotations

import sys

from virtual_insanity.cli import run_doctor_checks


def main() -> int:
    checks = run_doctor_checks()
    required_failed = [check for check in checks if check.required and not check.ok]
    for check in checks:
        mark = "PASS" if check.ok else ("FAIL" if check.required else "WARN")
        print(f"[{mark}] {check.name}: {check.detail}")
    return 1 if required_failed else 0


if __name__ == "__main__":
    sys.exit(main())
