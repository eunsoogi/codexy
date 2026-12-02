"""Destructive-command shell admission entrypoint."""

from __future__ import annotations

from .execution_context_types import ExecutionContext
from .shell_destructive_policy import POLICY
from .shell_evaluator import evaluate
from .shell_sequence import Denial


def denial(command: str, context: ExecutionContext) -> Denial:
    """Return the denying branch's reason from the same shell evaluation."""
    return evaluate(command, context, 0, POLICY)
