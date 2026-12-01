"""Tool definitions the model sees, and the dispatcher that runs them.

The mechanism is kept from the instructor's code: `TOOLS` holds the JSON schemas
the model sees, `HANDLERS` maps a tool name to a plain function over the database,
and `execute()` runs one tool and returns a JSON string. The two read-only tools
(app/tools/shift_tools.py) are registered below; the scheduling tools come with the
scheduling engine (M4).

A tool is added in two places that must agree:

    TOOLS.append({"name": "x", "description": "...", "input_schema": {...,
                  "additionalProperties": False}})
    HANDLERS["x"] = lambda db, tool_input, user_id: {"...": "..."}
"""
from __future__ import annotations

import json
import time
from typing import Any, Callable

from sqlalchemy.orm import Session

from ..logging_setup import error_fields, log_event
from . import shift_tools

ToolHandler = Callable[[Session, dict[str, Any], "int | None"], Any]

TOOLS: list[dict[str, Any]] = list(shift_tools.TOOL_SCHEMAS)
HANDLERS: dict[str, ToolHandler] = dict(shift_tools.HANDLERS)

MAX_RESULT_CHARS = 12000


def tool_names() -> set[str]:
    return {t["name"] for t in TOOLS}


def execute(name: str, tool_input: dict[str, Any], db: Session, *, user_id: int | None = None) -> str:
    """Run one tool and return its result as a JSON string for the model."""
    started = time.monotonic()
    status, extra = "ok", {}
    try:
        handler = HANDLERS.get(name)
        if handler is None:
            status, result = "unknown_tool", {"error": f"unknown tool '{name}'"}
        else:
            result = handler(db, _clean(tool_input), user_id)
    except shift_tools.ToolInputError as exc:  # the model's input was wrong: tell it plainly so it can correct itself
        status = "bad_input"
        result = {"error": str(exc)}
    except Exception as exc:  # the loop must survive a bad input; the model sees the error
        status, extra = "error", error_fields(exc)
        result = {"error": f"the tool failed unexpectedly ({type(exc).__name__})"}  # never the message: it may hold SQL parameters
    # Operational log: tool name, outcome and timing only; never the input or the result.
    log_event("tool_executed", "info" if status == "ok" else "warning", tool=name, status=status,
              duration_ms=int((time.monotonic() - started) * 1000), **extra)
    text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + '... (truncated)"}'
    return text


def _clean(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}
