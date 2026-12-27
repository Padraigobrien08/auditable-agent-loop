"""
The analyst: an agent that looks for patterns in past data, and answers what-ifs from it.

``investigate(question, data, budget, model)`` is self-contained and shares no state, so a lead
agent can later run several at once. See ``docs/decisions/2026-12-25-agent-core.md``.
"""

from .checks import answer_with
from .data import Dataset
from .events import Event, Finding, Report
from .explain import explain
from .explore import explore
from .insights import Column, Table, find_insights
from .investigator import Budget, Model, ModelTurn, ToolCall, investigate
from .records import Reading, Records
from .team import explore_as_team

__all__ = [
    "Budget", "Column", "Dataset", "Event", "Finding", "Model", "ModelTurn", "Reading", "Records", "Report", "Table", "ToolCall",
    "answer_with", "explain", "explore", "explore_as_team", "find_insights", "investigate",
]
