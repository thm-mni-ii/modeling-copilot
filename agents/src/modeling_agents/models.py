import asyncio
import os
import re
import time
import uuid
from typing import Any, AsyncIterator, Iterator, Literal

import yaml
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import BaseModel

from .settings import Settings


class ModelSpec(BaseModel):
    id: str
    provider: str
    structured_output: Literal["tool", "provider"] = "tool"
    context_window: int
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None
    temperature: float = 0.2
    delay_seconds: float = 0.0


class FakeChatModel(BaseChatModel):
    """Deterministic offline model for lifecycle checks."""

    delay_seconds: float = 0.0

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "FakeChatModel":
        return self

    def _reply(self, messages: list[BaseMessage]) -> AIMessage:
        last = messages[-1]
        if isinstance(last, ToolMessage):
            return AIMessage(content=f"Tool {last.name} returned: {last.content}")
        text = last.text if isinstance(last, HumanMessage) else ""
        if text.startswith("tool:"):
            call = {"name": text[len("tool:"):].strip(), "args": {}, "id": str(uuid.uuid4())}
            return AIMessage(content="", tool_calls=[call])
        count = sum(isinstance(m, HumanMessage) for m in messages)
        return AIMessage(content=f"Fake reply {count}: {text}")

    def _chunks(self, messages: list[BaseMessage]) -> list[ChatGenerationChunk]:
        reply = self._reply(messages)
        if reply.tool_calls:
            call = reply.tool_calls[0]
            chunk = AIMessageChunk(
                content="",
                tool_call_chunks=[{"name": call["name"], "args": "{}", "id": call["id"], "index": 0}],
            )
            return [ChatGenerationChunk(message=chunk)]
        return [ChatGenerationChunk(message=AIMessageChunk(content=w)) for w in re.findall(r"\S+\s*", reply.text)]

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        reply = self._reply(messages)
        reply.usage_metadata = None
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        for index, chunk in enumerate(self._chunks(messages)):
            if index:
                time.sleep(self.delay_seconds)
            yield chunk

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        for index, chunk in enumerate(self._chunks(messages)):
            if index:
                await asyncio.sleep(self.delay_seconds)
            yield chunk


def load_model_specs() -> dict[str, ModelSpec]:
    raw = yaml.safe_load(Settings.from_env().models_path.read_text(encoding="utf-8"))
    return {model_id: ModelSpec(id=model_id, **values) for model_id, values in raw["models"].items()}


def _expand(spec: ModelSpec) -> ModelSpec:
    values = {k: os.path.expandvars(v) if isinstance(v, str) else v for k, v in spec.model_dump().items()}
    missing = sorted({name for v in values.values() if isinstance(v, str) for name in re.findall(r"\$\{(\w+)\}", v)})
    if missing:
        raise ValueError(f"Model '{spec.id}' needs environment variable(s): {', '.join(missing)}")
    return ModelSpec(**values)


def create_chat_model(model_id: str) -> tuple[BaseChatModel, ModelSpec]:
    specs = load_model_specs()
    if model_id not in specs:
        raise ValueError(f"Unknown model '{model_id}'. Available: {', '.join(sorted(specs))}")
    spec = _expand(specs[model_id])
    if spec.provider == "fake":
        return FakeChatModel(delay_seconds=spec.delay_seconds), spec
    if spec.provider == "openai_compatible":
        from langchain_openai import ChatOpenAI

        model = ChatOpenAI(
            base_url=spec.base_url,
            api_key=spec.api_key,
            model=spec.model,
            temperature=spec.temperature,
            stream_usage=True,
        )
        return model, spec
    raise ValueError(f"Model '{model_id}' has unknown provider '{spec.provider}'")
