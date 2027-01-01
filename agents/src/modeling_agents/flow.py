"""LangGraph flow from a definition: agents, tool calls, branches and questions as nodes that share a state."""

import json
import operator
import re
from collections.abc import Callable
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode as ToolRunner
from langgraph.runtime import Runtime
from langgraph.types import Command, RetryPolicy, interrupt

from .context import RunContext
from .definitions import AgentNode, Condition, Definition, InputNode, NodePolicy, RouterNode, StateField, ToolNode, targets
from .middleware.context_stats import emit_snapshot, estimate_segments
from .models import create_chat_model
from .registry import BuildContext

# Readable like state fields, but owned by the platform.
READABLE = {"user_message", "task", "diagram"}
_TYPES = {"text": str, "number": float, "boolean": bool, "list": list, "object": dict}


def _merge(current: dict | None, update: dict | None) -> dict:
    """Merge updates within a run; None (the start of a run) resets the field."""
    return {} if update is None else {**(current or {}), **update}


def _append(current: list | None, update: list | None) -> list:
    return [] if update is None else [*(current or []), *update]


def _state_schema(fields: list[StateField]) -> type:
    # A field without reducer takes one value per step: LangGraph rejects parallel writes instead of losing one.
    own = {f.name: Annotated[list, _append] if f.append else _TYPES[f.type] | None for f in fields}
    base = {"messages": Annotated[list[AnyMessage], add_messages], "visits": Annotated[dict[str, int], _merge]}
    return TypedDict("FlowState", {**base, **own}, total=False)


def reset_state(definition: Definition) -> dict[str, Any]:
    """Update at the start of a run: clears the counters and the fields that do not survive a run."""
    return {"visits": None, **{f.name: None for f in definition.flow.state if not f.keep}}


def _read(state: dict[str, Any], context: RunContext | None, path: str) -> Any:
    name, *keys = path.split(".")
    if name == "user_message":
        value: Any = next((m.text for m in reversed(state["messages"]) if isinstance(m, HumanMessage)), "")
    elif name in READABLE:
        value = getattr(context, name) if context else None
    else:
        value = state.get(name)
    for key in keys:
        if isinstance(value, list) and key.isdigit():
            value = value[int(key)] if int(key) < len(value) else None
        else:
            value = value.get(key) if isinstance(value, dict) else None
    return value


def _convert(field: StateField, value: Any) -> Any:
    """A model or tool returns text; the field decides what it means. A misfit is an error of the step."""
    expected = _TYPES[field.type]
    if isinstance(value, str) and field.type != "text":
        try:
            value = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", value.strip()))
        except ValueError:
            raise ValueError(f"The result does not fit the field '{field.name}' ({field.type})") from None
    if field.type == "text" and not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False)
    if field.type == "number" and isinstance(value, int) and not isinstance(value, bool):
        value = float(value)
    if not isinstance(value, expected):
        raise ValueError(f"The result does not fit the field '{field.name}' ({field.type})")
    return value


def _write(fields: dict[str, StateField], name: str, value: Any) -> dict[str, Any]:
    converted = _convert(fields[name], value)
    return {name: [converted] if fields[name].append else converted}


def _conversation(state: dict[str, Any], context: RunContext | None, reads: list[str]) -> list[BaseMessage]:
    """The history plus what a node needs on top; added messages never reach the stored history."""
    messages = list(state["messages"])
    values = {path: value for path in reads if (value := _read(state, context, path)) not in (None, "", [], {})}
    if values:
        parts = "\n\n".join(
            f"## {path}\n{value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}" for path, value in values.items()
        )
        note = f"[System note]\nData from earlier internal steps. The user does not see it, so do not refer to it as known:\n\n{parts}"
        # In front of the last user message: chat templates expect the conversation to end with the user.
        last_user = max((i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), default=len(messages))
        messages.insert(last_user, HumanMessage(note))
    if isinstance(messages[-1], AIMessage):
        messages.append(HumanMessage("[System note]\nContinue with your step."))
    return messages


def _agent_node(node: AgentNode, agent: CompiledStateGraph, extra: dict[str, Any], fields: dict[str, StateField]):
    async def run(state, runtime: Runtime[RunContext]) -> dict[str, Any]:
        messages = _conversation(state, runtime.context, node.reads)
        # The step limit of the flow must not apply inside the loop; the call limits end it.
        result = await agent.ainvoke({"messages": messages, **extra}, {"recursion_limit": 1000})
        known = {m.id for m in state["messages"]}
        # Notes added by `_conversation` and summaries are human messages; neither belongs into the shared history.
        produced = [m for m in result["messages"] if m.id not in known and not isinstance(m, HumanMessage)]
        if not node.writes:
            return {"messages": produced}
        value = result.get("structured_response") if node.response_format else None
        if value is None:
            value = next((m.text for m in reversed(produced) if isinstance(m, AIMessage) and m.text.strip()), "")
        return _write(fields, node.writes, value)

    return run


def _tool_node(node: ToolNode, tool: Any, fields: dict[str, StateField]):
    runner = ToolRunner([tool], handle_tool_errors=False)

    async def run(state, runtime: Runtime[RunContext]) -> dict[str, Any]:
        args = {
            name: _read(state, runtime.context, argument.field) if argument.field else argument.value
            for name, argument in node.arguments.items()
        }
        call = {"type": "tool_call", "name": tool.name, "args": args, "id": node.id}
        message = (await runner.ainvoke([call]))["messages"][0]
        if message.status == "error":  # MCP tools report errors as a result
            raise RuntimeError(f"{tool.name}: {message.text}")
        return _write(fields, node.writes, message.text) if node.writes else {}

    return run


def _pick(reply: str, names: list[str]) -> str | None:
    """The branch named last in the reply: models that reason first still end with their choice."""
    found = [(m.start(), name) for name in names for m in re.finditer(rf"(?<![\w-]){re.escape(name)}(?![\w-])", reply)]
    return max(found)[1] if found else None


def _matches(condition: Condition, value: Any) -> bool:
    empty = value in (None, "", [], {})
    if condition.operator in ("empty", "not_empty"):
        return empty == (condition.operator == "empty")
    expected = condition.value
    if condition.operator == "contains":
        # `in` on a text needs a text; a list or object is searched for the entry itself.
        return not empty and (str(expected).casefold() in value.casefold() if isinstance(value, str) else isinstance(value, (list, dict)) and expected in value)
    if condition.operator in ("greater", "less"):
        try:
            return {"greater": operator.gt, "less": operator.lt}[condition.operator](float(value), float(expected))
        except (TypeError, ValueError):
            return False
    same = value.strip().casefold() == str(expected).strip().casefold() if isinstance(value, str) else value == expected
    return same == (condition.operator == "equals")


def _router_node(definition: Definition, node: RouterNode, settings: dict[str, Any]):
    by_name = {branch.name: branch for branch in node.branches}
    options = "\n".join(f"- {b.name}: {b.description}" for b in node.branches)
    prompt = (
        f"{node.instructions}\n\nChoose the next step for the conversation below. Options:\n{options}\n\n"
        f"Reply with exactly one option name and nothing else."
    )
    if node.decide_by == "model":
        model, spec = create_chat_model(node.model or definition.model, {**settings, "temperature": node.model_settings.temperature or 0})

    async def run(state, runtime: Runtime[RunContext]) -> Command:
        visits = (state.get("visits") or {}).get(node.id, 0) + 1
        choice = None
        if visits <= node.max_visits and node.decide_by == "rules":
            choice = next((b.name for b in node.branches if _matches(b.condition, _read(state, runtime.context, b.condition.field))), None)
        elif visits <= node.max_visits:
            messages = [SystemMessage(prompt), *_conversation(state, runtime.context, node.reads)]
            # Not the user's answer: the tag keeps the tokens out of the message stream.
            reply = await model.ainvoke(messages, {"tags": ["nostream"]})
            emit_snapshot(
                estimate_segments(prompt, [], messages[1:]), reply, spec.context_window, model_call=1, agent=node.id
            )
            choice = _pick(reply.text, list(by_name))
        target = by_name[choice].target if choice else node.fallback
        return Command(goto=target or END, update={"visits": {node.id: visits}})

    return run


def _input_node(node: InputNode, fields: dict[str, StateField]):
    def run(state) -> dict[str, Any]:
        answer = str(interrupt({"type": "question", "question": node.question}))
        update = {"messages": [AIMessage(node.question), HumanMessage(answer)]}
        return update | (_write(fields, node.writes, answer) if node.writes else {})

    return run


def _policy(policy: NodePolicy, on_error: str | None) -> dict[str, Any]:
    options: dict[str, Any] = {"defer": policy.defer, "timeout": policy.timeout}
    if policy.max_attempts > 1:
        options["retry_policy"] = RetryPolicy(
            max_attempts=policy.max_attempts, initial_interval=policy.initial_interval, backoff_factor=policy.backoff_factor
        )
    if on_error:

        def handle(state) -> Command:
            return Command(goto=on_error)

        options["error_handler"] = handle
    return options


def build_flow(
    definition: Definition,
    *,
    build_agent_node: Callable[[AgentNode], tuple[CompiledStateGraph, dict[str, Any]]],
    router_settings: Callable[[RouterNode], dict[str, Any]],
    tools: dict[str, Any],
    context: BuildContext,
    checkpointer: Any = None,
) -> CompiledStateGraph:
    fields = {f.name: f for f in definition.flow.state}
    graph = StateGraph(_state_schema(definition.flow.state), context_schema=RunContext)
    for node in definition.flow.nodes:
        if isinstance(node, RouterNode):
            successors = tuple({target or END for target in targets(node)})
            graph.add_node(node.id, _router_node(definition, node, router_settings(node)), destinations=successors)
            continue
        if isinstance(node, InputNode):
            graph.add_node(node.id, _input_node(node, fields))
        else:
            if isinstance(node, AgentNode):
                action = _agent_node(node, *build_agent_node(node), fields)
            else:
                action = _tool_node(node, tools[node.tool.name].build(node.tool.config, context), fields)
            graph.add_node(node.id, action, **_policy(node.policy, node.on_error))
        for target in node.next or [END]:
            graph.add_edge(node.id, target)
    graph.add_edge(START, definition.flow.entry)
    return graph.compile(checkpointer=checkpointer)
