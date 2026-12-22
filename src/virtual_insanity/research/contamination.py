"""Heuristic benchmark-source restrictions. Not a completeness claim."""

from __future__ import annotations

from urllib.parse import urlparse

from virtual_insanity.core.errors import ToolError

# shortcut: substring/host heuristics, upgrade when a maintained denylist exists
_BLOCKED_HOST_PARTS = (
    "gaia-benchmark",
    "gaia_benchmark",
)
_BLOCKED_PATH_PARTS = (
    "/datasets/gaia-benchmark",
    "/gaia-benchmark/gaia",
    "/spaces/gaia-benchmark",
    "/ground-truth",
    "/ground_truth",
    "/answer-key",
    "/answer_key",
    "/answers.json",
    "/gaia/answers",
    "/student-submission",
    "/student_submissions",
    "final_assignment",
    "final-assignment",
)
_BLOCKED_QUERY_PARTS = ("gaia+answers", "gaia%20answers", "gaia answers")


def url_is_contaminated(url: str) -> bool:
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()
    query = (parsed.query or "").lower()
    blob = f"{host}{path}?{query}"
    if any(part in host for part in _BLOCKED_HOST_PARTS):
        return True
    if any(part in path for part in _BLOCKED_PATH_PARTS):
        return True
    if "answers.json" in path.split("/")[-1:]:
        return True
    if any(part in blob for part in _BLOCKED_QUERY_PARTS):
        return True
    return bool("gaia" in host and "solution" in blob)


_GAIA_TEXT_SIGNALS = ("benchmark", "answer", "solution", "validation", "level 1", "level 2")
_COURSE_TEXT_SIGNALS = ("unit 4", "unit4", "final assignment", "final_assignment")


def hit_is_contaminated(url: str, title: str, snippet: str) -> bool:
    """Search hits are also screened by text: open-web results can quote benchmark answers."""
    if url_is_contaminated(url):
        return True
    text = f"{title} {snippet}".lower()
    if "gaia" in text and any(signal in text for signal in _GAIA_TEXT_SIGNALS):
        return True
    course = "agents course" in text or "agents-course" in text
    return course and any(signal in text for signal in _COURSE_TEXT_SIGNALS)


def reject_contaminated_url(url: str) -> None:
    if url_is_contaminated(url):
        raise ToolError(
            "url is blocked by the benchmark-source policy",
            code="benchmark_source_blocked",
        )
