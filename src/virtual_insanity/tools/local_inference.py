"""Shared lock so large local models run sequentially."""

from __future__ import annotations

import threading

INFERENCE_LOCK = threading.Lock()
