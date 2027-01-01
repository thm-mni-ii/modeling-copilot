from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from .context_stats import emit_snapshot, estimate_segments

_REQUEST = "Return the result of this conversation in the requested format. Use only what is stated above."


class EnsureStructuredResponse(AgentMiddleware):
    """Guarantees the structured response that a definition promises.

    LangChain asks the model to answer through a tool call, but servers such as Ollama do not enforce it: the agent then
    ends with plain text and no error. In that case one more call without tools is bound to the schema.
    """

    def __init__(self, model: BaseChatModel, schema: dict[str, Any], instructions: str, context_window: int, agent: str | None) -> None:
        super().__init__()
        self._model = model.with_structured_output(schema, method="json_schema", include_raw=True)
        self._instructions, self._context_window, self._agent = instructions, context_window, agent

    def before_agent(self, state, runtime) -> dict[str, Any]:
        return {"structured_response": None}  # the one of the previous run

    async def aafter_agent(self, state, runtime) -> dict[str, Any] | None:
        if state.get("structured_response") is not None:
            return None
        messages = [*state["messages"], HumanMessage(_REQUEST)]
        result = await self._model.ainvoke([SystemMessage(self._instructions), *messages])
        segments = estimate_segments(self._instructions, [], messages)
        emit_snapshot(segments, result["raw"], self._context_window, model_call=state.get("run_model_call_count", 0) + 1, agent=self._agent)
        if result["parsed"] is None:
            raise ValueError(f"The model did not return the structured response: {result['parsing_error'] or result['raw'].text[:200]}")
        return {"structured_response": result["parsed"]}
