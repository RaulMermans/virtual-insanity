"""Local observability. No automatic external telemetry."""

from virtual_insanity.observability.events import EventType, TraceEvent
from virtual_insanity.observability.local_sink import LocalJsonlSink, TraceSink

__all__ = ["EventType", "LocalJsonlSink", "TraceEvent", "TraceSink"]
