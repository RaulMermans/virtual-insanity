"""Execution policy and future adapter boundaries."""

from virtual_insanity.execution.policy import ExecutionPolicy, authorize_action, load_policy

__all__ = ["ExecutionPolicy", "authorize_action", "load_policy"]
