from __future__ import annotations

import time
from typing import Any

from google.adk.agents.callback_context import CallbackContext

from apps.shared.event_store import append_events, get_engine, new_event
from apps.shared.schemas import EventType


_tool_start_times: dict[str, float] = {}


def before_tool_callback(ctx: CallbackContext, tool_name: str, args: dict[str, Any]) -> None:
    _tool_start_times[tool_name] = time.perf_counter()
    event = new_event(
        session_id=ctx.session.id,
        event_type=EventType.TOOL_CALL_REQUESTED,
        payload={"tool": tool_name, "args": args},
        quote_id=ctx.session.state.get("quote_id"),
    )
    append_events(get_engine(), [event])


def after_tool_callback(
    ctx: CallbackContext, tool_name: str, args: dict[str, Any], result: Any
) -> None:
    start = _tool_start_times.pop(tool_name, None)
    duration_ms = (time.perf_counter() - start) * 1000 if start else None
    events = [
        new_event(
            session_id=ctx.session.id,
            event_type=EventType.TOOL_CALL_COMPLETED,
            payload={"tool": tool_name, "result": result},
            quote_id=ctx.session.state.get("quote_id"),
        )
    ]
    if duration_ms is not None:
        events.append(
            new_event(
                session_id=ctx.session.id,
                event_type=EventType.LATENCY_MEASURED,
                payload={"tool": tool_name, "duration_ms": duration_ms},
                quote_id=ctx.session.state.get("quote_id"),
            )
        )
    append_events(get_engine(), events)
