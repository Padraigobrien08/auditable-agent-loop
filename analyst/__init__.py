"""
The analyst: an agent that answers a what-if by running experiments on past data.

``investigate(question, data, budget, model)`` is self-contained and shares no state, so a lead
agent can later run several at once. See ``docs/decisions/2026-12-25-agent-core.md``.
"""

from .checks import answer_with
from .data import Dataset
from .events import Event, Finding
from .investigator import Budget, Model, ModelTurn, ToolCall, investigate

__all__ = ["Budget", "Dataset", "Event", "Finding", "Model", "ModelTurn", "ToolCall", "answer_with", "investigate"]
