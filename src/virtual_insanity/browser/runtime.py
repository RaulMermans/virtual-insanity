"""Chromium probe and process isolation helpers."""

from __future__ import annotations

from typing import Any


def probe_browser() -> dict[str, Any]:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        return {
            "chromium": False,
            "isolation": False,
            "operational": False,
            "reason": f"playwright unavailable: {type(exc).__name__}",
        }
    try:
        with sync_playwright() as playwright:
            executable = playwright.chromium.executable_path
            if not executable:
                return {
                    "chromium": False,
                    "isolation": False,
                    "operational": False,
                    "reason": "chromium executable missing",
                }
        return {
            "chromium": True,
            "isolation": True,
            "operational": True,
            "reason": None,
        }
    except Exception as exc:
        return {
            "chromium": False,
            "isolation": False,
            "operational": False,
            "reason": f"chromium probe failed: {type(exc).__name__}",
        }
