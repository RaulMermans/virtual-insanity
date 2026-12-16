"""Chromium probe. Discovery, launch, fixture policy, and OS isolation are distinct claims."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def probe_browser(*, launch: bool = True) -> dict[str, Any]:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        return {
            "chromium": False,
            "chromium_executable": False,
            "launch": False,
            "isolation": False,
            "fixture_isolation": False,
            "open_internet_isolation": False,
            "operational": False,
            "reason": f"playwright unavailable: {type(exc).__name__}",
        }
    executable = False
    launched = False
    reason: str | None = None
    try:
        with sync_playwright() as playwright:
            path = playwright.chromium.executable_path
            executable = Path(path).is_file()
            if not executable:
                reason = "chromium executable missing"
            elif launch:
                browser = playwright.chromium.launch(headless=True)
                try:
                    page = browser.new_page()
                    page.close()
                    launched = True
                finally:
                    browser.close()
    except Exception as exc:
        reason = f"chromium probe failed: {type(exc).__name__}"
    # Fixture origin routing is implemented in the session worker; this is not a netns.
    fixture_isolation = executable
    return {
        "chromium": executable,
        "chromium_executable": executable,
        "launch": launched,
        "isolation": fixture_isolation,
        "fixture_isolation": fixture_isolation,
        "open_internet_isolation": False,
        "operational": launched if launch else executable,
        "reason": None
        if launched or (not launch and executable)
        else reason or "chromium launch failed",
    }
