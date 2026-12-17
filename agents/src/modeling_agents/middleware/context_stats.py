import json
import math
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.config import get_stream_writer


def _tokens(chars: int) -> int:
    return math.ceil(chars / 4)


class ContextStatsMiddleware(AgentMiddleware):
    """Emits a `context_snapshot` custom event for every model call."""

    def __init__(self, context_window: int) -> None:
        super().__init__()
        self.context_window = context_window

    def _segments(self, request: Any) -> dict[str, int]:
        system = request.system_message.text if request.system_message else ""
        tools = json.dumps([convert_to_openai_tool(t) for t in request.tools])
        tool_results = sum(len(m.text) for m in request.messages if isinstance(m, ToolMessage))
        history = sum(len(m.text) for m in request.messages if not isinstance(m, ToolMessage))
        return {
            "system": _tokens(len(system)),
            "tools": _tokens(len(tools)),
            "history": _tokens(history),
            "tool_results": _tokens(tool_results),
        }

    def _emit(self, request: Any, response: Any, segments: dict[str, int]) -> None:
        # Run-local call number: ModelCallLimitMiddleware increments this counter after each call.
        call_number = request.state.get("run_model_call_count", 0) + 1
        usage = next(
            (m.usage_metadata for m in response.result if isinstance(m, AIMessage) and m.usage_metadata), None
        )
        exact = bool(usage and usage.get("input_tokens"))
        used = usage["input_tokens"] if exact else sum(segments.values())
        get_stream_writer()(
            {
                "type": "context_snapshot",
                "model_call": call_number,
                "segments": segments,
                "used": used,
                "exact": exact,
                "output_tokens": usage.get("output_tokens") if usage else None,
                "context_window": self.context_window,
                "free": self.context_window - used,
            }
        )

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
