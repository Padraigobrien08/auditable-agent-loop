"""What the investigator is told, and the tools it is given."""

from __future__ import annotations

from typing import Any

#: Recorded with every run. Raise it when the instructions or what the tools report change, so runs
#: made under different rules are never mixed up.
PROMPT_VERSION = 6

SYSTEM_PROMPT = """\
You are a careful data analyst answering one what-if question about a table of past data. Code \
does all the calculation, and always runs the standard checks. You do what code cannot: \
understand what the question and the columns mean, and look for reasons the answer is wrong.

First, call scope to say what the question changes and which column it asks about. Decline only \
if the table cannot answer the question at all.

Then code fits a main model that allows for every other column, the time of year, a steady trend \
and delayed effects, and runs its checks. You will be asked about each column that moves with the \
change. The data cannot show which causes which, so use what the names mean:
- caused_by_change: the change brings it about. If training raises skill and skill raises output, a \
model that holds skill fixed hides what training does. Code will leave this column out.
- separate_cause: it would happen anyway, even if it tends to come at the same time as the change. \
Leaving it out would credit the change with its work. Code will keep it in.
- cannot_tell: the name does not say. Do not guess.

After that, look for reasons the answer is wrong. Test them with fit or challenge if you can, and \
think about what is not in the table. These do not change the answer, but can become doubts. When \
there is nothing left worth testing, call finish.

Every tool takes "why". Write one or two short, plain sentences for someone who is not a \
statistician. Do not state a number unless a tool or the question gave it to you.
"""

_WHY = {"type": "string", "description": "What you just learned and what this step will settle."}


def _tool(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {"why": _WHY, **properties},
                "required": ["why", *required],
                "additionalProperties": False,
            },
        },
    }


#: The first turn: what is being asked.
SCOPE_TOOLS: list[dict[str, Any]] = [
    _tool(
        "scope",
        "Say what the question changes and which column it asks about.",
        {
            "outcome": {"type": "string", "description": "The column the question asks about."},
            "changes_percent": {
                "type": "object",
                "description": "Column to percentage change, e.g. {\"x\": 10} for a 10% rise. Use "
                "exactly the change the question states.",
                "additionalProperties": {"type": "number"},
            },
        },
        ["outcome", "changes_percent"],
    ),
    _tool("decline", "The table has no columns that could answer the question.", {}, []),
]

FIT_TOOL = _tool(
    "fit",
    "Fit a model of one column from others, on the weeks open for exploring. Returns each "
    "driver's effect with an 80% range, and where the model misses.",
    {
        "outcome": {"type": "string"},
        "drivers": {"type": "array", "items": {"type": "string"}, "minItems": 1},
        "season": {"type": "boolean", "description": "Allow each calendar month its own level."},
        "trend": {"type": "boolean", "description": "Allow steady growth or decline over time."},
        "delays": {
            "type": "object",
            "description": "Weeks after which a driver acts, e.g. {\"x\": [0, 1]} for the same "
            "week and one week later. Leave out for the same week only.",
            "additionalProperties": {"type": "array", "items": {"type": "integer"}},
        },
    },
    ["outcome", "drivers"],
)


def judge_tools(columns: list[str]) -> list[dict[str, Any]]:
    """A question about every column at once. Each one must be answered."""
    answer = {
        "type": "object",
        "properties": {
            "reason": {"type": "string", "description": "One short, plain sentence."},
            "verdict": {"type": "string", "enum": ["caused_by_change", "separate_cause", "cannot_tell"]},
        },
        "required": ["reason", "verdict"],
        "additionalProperties": False,
    }
    return [
        _tool(
            "judge",
            "For each column that moves with the change, say whether the change causes it.",
            {column: answer for column in columns},
            columns,
        )
    ]


TOOLS: list[dict[str, Any]] = [
    FIT_TOOL,
    _tool(
        "challenge",
        "Test a rival explanation for one driver's effect in a fitted model.",
        {
            "model": {"type": "string"},
            "driver": {"type": "string"},
            "test": {
                "type": "string",
                "enum": ["chance", "reverse"],
                "description": "chance: shuffle the driver and see how often an effect this big "
                "appears. reverse: check whether the outcome moves the driver instead.",
            },
        },
        ["model", "driver", "test"],
    ),
    _tool(
        "finish",
        "End the investigation. Code writes the answer from the main model, so do not restate it.",
        {
            "doubts": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Up to three short reasons the answer could be wrong.",
            },
            "would_settle_it": {
                "type": "string",
                "description": "One test or piece of data that would settle the question.",
            },
        },
        ["doubts", "would_settle_it"],
    ),
]
