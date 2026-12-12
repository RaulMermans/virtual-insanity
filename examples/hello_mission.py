"""Programmatic dry-run of the compiled smoke graph."""

from __future__ import annotations

from virtual_insanity.config import load_settings
from virtual_insanity.core.contracts import MissionRequest
from virtual_insanity.core.graph import run_mission
from virtual_insanity.observability.local_sink import LocalJsonlSink


def main() -> None:
    settings = load_settings()
    request = MissionRequest(objective="Hello World", dry_run=True)
    sink = LocalJsonlSink(settings.traces_dir(), enabled=settings.trace_enabled)
    result = run_mission(request, sink)
    print(result.status.value, result.run_id, result.output.get("message"))


if __name__ == "__main__":
    main()
