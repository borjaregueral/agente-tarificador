from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any, AsyncGenerator, Awaitable, Callable

from google.adk.agents import BaseAgent
from pydantic import ConfigDict, Field
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events.event import Event
from google.adk.events.event_actions import EventActions
from google.adk.tools.tool_context import ToolContext
from google.adk.tools.base_tool import BaseTool
from google.genai import types

from apps.shared.event_store import append_events, get_engine, new_event
from apps.shared.schemas import EventType


HandlerFn = Callable[[InvocationContext], Awaitable[dict[str, Any] | None]]


@dataclass
class ToolCallResult:
    name: str
    result: Any
    duration_ms: float


class DeterministicAgent(BaseAgent):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    handler: HandlerFn | None = Field(default=None)
    role_name: str | None = None
    before_tool_callback: Callable[[CallbackContext, str, dict[str, Any]], None] | None = None
    after_tool_callback: (
        Callable[[CallbackContext, str, dict[str, Any], Any], None] | None
    ) = None

    def __init__(
        self,
        *,
        name: str,
        description: str = "",
        handler: HandlerFn | None = None,
        role_name: str | None = None,
        before_tool_callback: Callable[[CallbackContext, str, dict[str, Any]], None] | None = None,
        after_tool_callback: Callable[[CallbackContext, str, dict[str, Any], Any], None]
        | None = None,
    ) -> None:
        super().__init__(
            name=name,
            description=description,
            handler=handler,
            role_name=role_name,
            before_tool_callback=before_tool_callback,
            after_tool_callback=after_tool_callback,
        )

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        if not self.handler:
            return
        start = time.perf_counter()
        result = await self.handler(ctx)
        duration_ms = (time.perf_counter() - start) * 1000
        event = new_event(
            session_id=ctx.session.id,
            event_type=EventType.LATENCY_MEASURED,
            payload={"stage": self.name, "duration_ms": duration_ms},
            quote_id=ctx.session.state.get("quote_id"),
        )
        append_events(get_engine(), [event])
        if result is None:
            return
        yield _event_from_payload(self.name, result, self.role_name)

    async def _run_live_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        async for event in self._run_async_impl(ctx):
            yield event

    async def run_tool(
        self,
        ctx: InvocationContext,
        tool_name: str,
        tool_callable: Callable[[], Awaitable[Any]],
    ) -> ToolCallResult:
        callback_ctx = CallbackContext(ctx)
        if self.before_tool_callback:
            self.before_tool_callback(callback_ctx, tool_name, {})
        start = time.perf_counter()
        result = await tool_callable()
        duration_ms = (time.perf_counter() - start) * 1000
        if self.after_tool_callback:
            self.after_tool_callback(callback_ctx, tool_name, {}, result)
        return ToolCallResult(name=tool_name, result=result, duration_ms=duration_ms)

    async def run_adk_tool(
        self, ctx: InvocationContext, tool: BaseTool, args: dict[str, Any]
    ) -> ToolCallResult:
        tool_context = ToolContext(invocation_context=ctx)
        callback_ctx = CallbackContext(ctx)
        if self.before_tool_callback:
            self.before_tool_callback(callback_ctx, tool.name, args)
        start = time.perf_counter()
        result = await tool.run_async(args=args, tool_context=tool_context)
        duration_ms = (time.perf_counter() - start) * 1000
        if self.after_tool_callback:
            self.after_tool_callback(callback_ctx, tool.name, args, result)
        return ToolCallResult(name=tool.name, result=result, duration_ms=duration_ms)


def _event_from_payload(author: str, payload: dict[str, Any], role_name: str | None) -> Event:
    content = None
    if "text" in payload:
        content = types.Content(
            role="assistant",
            parts=[types.Part(text=payload["text"])],
        )
    if role_name and "role_name" not in payload:
        payload = dict(payload)
        payload["role_name"] = role_name
    actions_payload = payload.get("actions")
    actions = EventActions(**actions_payload) if actions_payload else EventActions()
    return Event(author=author, content=content, custom_metadata=payload, actions=actions)
