from __future__ import annotations

import pytest

from virtual_insanity.core.errors import ToolError
from virtual_insanity.research.contamination import reject_contaminated_url, url_is_contaminated


def test_known_solution_hosts_blocked() -> None:
    assert url_is_contaminated("https://huggingface.co/datasets/gaia-benchmark/GAIA")
    assert url_is_contaminated("https://example.com/answers.json")
    assert not url_is_contaminated("https://en.wikipedia.org/wiki/Gold")
    assert not url_is_contaminated("https://agents-course-unit4-scoring.hf.space/questions")


def test_fetch_rejects_contaminated_url() -> None:
    with pytest.raises(ToolError, match="benchmark-source"):
        reject_contaminated_url("https://github.com/gaia-benchmark/GAIA/blob/main/answers.json")
