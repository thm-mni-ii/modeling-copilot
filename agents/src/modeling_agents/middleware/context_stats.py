import json
import math
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.config import get_stream_writer


def _tokens(chars: int) -> int:
    return math.ceil(chars / 4)


def estimate_segments(system: str, tools: list[Any], messages: list[BaseMessage]) -> dict[str, int]:
    return {
        "system": _tokens(len(system)),
        "tools": _tokens(len(json.dumps([convert_to_openai_tool(t) for t in tools]))) if tools else 0,
        "history": _tokens(sum(len(m.text) for m in messages if not isinstance(m, ToolMessage))),
        "tool_results": _tokens(sum(len(m.text) for m in messages if isinstance(m, ToolMessage))),
    }


def emit_snapshot(
    segments: dict[str, int], reply: BaseMessage | None, context_window: int, *, model_call: int, agent: str | None
) -> None:
    """`agent` names the subagent or flow node that made the call; None is the main agent."""
    usage = getattr(reply, "usage_metadata", None)
    exact = bool(usage and usage.get("input_tokens"))
    used = usage["input_tokens"] if exact else sum(segments.values())
    get_stream_writer()(
        {
            "type": "context_snapshot",
            "agent": agent,
            "model_call": model_call,
            "segments": segments,
            "used": used,
            "exact": exact,
            "output_tokens": usage.get("output_tokens") if usage else None,
            "context_window": context_window,
            "free": context_window - used,
        }
    )


class ContextStatsMiddleware(AgentMiddleware):
    """Emits a `context_snapshot` custom event for every model call."""

    def __init__(self, context_window: int, agent: str | None = None) -> None:
        super().__init__()
        self.context_window = context_window
        self.agent = agent

    def _segments(self, request: Any) -> dict[str, int]:
        system = request.system_message.text if request.system_message else ""
        return estimate_segments(system, request.tools, request.messages)

    def _emit(self, request: Any, response: Any, segments: dict[str, int]) -> None:
        reply = next((m for m in response.result if isinstance(m, AIMessage)), None)
        # Run-local call number: ModelCallLimitMiddleware increments this counter after each call.
        call_number = request.state.get("run_model_call_count", 0) + 1
        emit_snapshot(segments, reply, self.context_window, model_call=call_number, agent=self.agent)

    def wrap_model_call(self, request, handler):
        segments = self._segments(request)
        response = handler(request)
        self._emit(request, response, segments)
        return response

    async def awrap_model_call(self, request, handler):
        segments = self._segments(request)
        response = await handler(request)
        self._emit(request, response, segments)
        return response
