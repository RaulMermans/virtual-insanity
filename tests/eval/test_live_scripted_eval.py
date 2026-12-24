from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from evals.run_live_scripted import load_cases, run_case

from virtual_insanity.browser.runtime import probe_browser

BROWSER = probe_browser()["operational"]


@pytest.mark.parametrize("case", load_cases(), ids=lambda case: case["id"])
def test_live_scripted_case(case: dict[str, Any], tmp_path: Path) -> None:
    if case.get("browser") and not BROWSER:
        pytest.skip("Chromium is not operational")
    seen = run_case(case, tmp_path)
    assert {key: seen[key] for key in case["expect"]} == case["expect"]
    assert case.get("intelligence_claim") is not True
