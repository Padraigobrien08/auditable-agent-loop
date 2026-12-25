"""What the investigator is told, and the tools it is given."""

from __future__ import annotations

from typing import Any

#: Recorded with every run. Raise it when the instructions or what the tools report change, so runs
#: made under different rules are never mixed up.
PROMPT_VERSION = 3

SYSTEM_PROMPT = """\
You are a careful data analyst. You answer one what-if question about a table of past data by \
running experiments with the tools. The tools do all the calculation.

How to work:
- Start by looking at the data.
- Fit the simplest model that could answer the question first. Then change one thing at a time, so \
you can see what each change does to the answer. If the answer moves, find out why.
- Let each result decide your next step. A model's misses are clues: if they cluster in some \
weeks or months, something is missing from the model.
- Past data is not an experiment. Two things that move together may share a cause, act late, or \
run backwards. Look for the explanation that would make your answer wrong, and test it.
- Keep more than one reasonable model when the data cannot tell them apart.
- When independent experiments would help, ask for them in the same turn.
- When you are ready, compare the models on the held-back weeks. You can do this once, and you \
cannot fit new models afterwards. Then simulate the change the question asks for, and finish.
- Decline if the data cannot answer the question. That is a good outcome, not a failure.

Every tool takes "why". Write one or two short, plain sentences for someone who is not a \
statistician: what you just learned, and what this step will settle. Do not state a number \
unless a tool or the question gave it to you.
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


TOOLS: list[dict[str, Any]] = [
    _tool("look", "Summarise the columns and list relations that hold exactly in every row.", {}, []),
    _tool(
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
    ),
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
        "compare",
        "Score every fitted model on the held-back weeks and drop the ones that do clearly worse. "
        "Can be used once, and no models can be fitted afterwards.",
        {"outcome": {"type": "string", "description": "The column the models explain."}},
        ["outcome"],
    ),
    _tool(
        "simulate",
        "Run the question's change through the models that were kept.",
        {
            "changes_percent": {
                "type": "object",
                "description": "Driver to percentage change, e.g. {\"x\": 10} for a 10% rise. Use "
                "exactly the change the question states.",
                "additionalProperties": {"type": "number"},
            }
        },
        ["changes_percent"],
    ),
    _tool(
        "finish",
        "End the investigation. The answer is written from the simulation, so do not restate it.",
        {
            "status": {"type": "string", "enum": ["answered", "declined"]},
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
        ["status", "doubts", "would_settle_it"],
    ),
]
