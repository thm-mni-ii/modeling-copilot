"""Turns a definition into a runnable graph. The editor, the orchestrator and the session pods share this one path."""

import json
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from deepagents import (
    FilesystemMiddleware,
    FilesystemPermission,
    GeneralPurposeSubagentProfile,
    HarnessProfile,
    SubAgentMiddleware,
    create_deep_agent,
    register_harness_profile,
)
from deepagents.backends import CompositeBackend, StateBackend, StoreBackend
from deepagents.backends.utils import create_file_data
from deepagents.middleware.subagents import GENERAL_PURPOSE_SUBAGENT
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    HumanInTheLoopMiddleware,
    ModelCallLimitMiddleware,
    ToolCallLimitMiddleware,
)
from langchain.agents.structured_output import AutoStrategy, ProviderStrategy, ToolStrategy
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langgraph.graph.state import CompiledStateGraph

from .context import RunContext
from .definitions import AgentNode, DeepOptions, Definition, Harness, Loop, ModelSettings, Skill, Subagent, Use
from .flow import build_flow, reset_state
from .middleware.catalog import MIDDLEWARE
from .middleware.context_stats import ContextStatsMiddleware
from .middleware.structured import EnsureStructuredResponse
from .models import create_chat_model
from .registry import BuildContext, Registry, resolve
from .tools import ASK_USER, TOOLS, skill_tool

SKILLS_ROOT = "/skills/"
NOTES_ROOT = "/memories/"  # written by the agent, kept per user
NOTES_FILE = f"{NOTES_ROOT}AGENTS.md"
NOTES_PROMPT = (
    f"You keep notes about this user in {NOTES_FILE}. They are still there in later sessions. "
    "Create the file with `write_file` if it does not exist, and change it with `edit_file`."
)
_STRATEGIES = {"auto": AutoStrategy, "tool": ToolStrategy, "provider": ProviderStrategy}

# Deep Agents adds this subagent itself, without our limits and statistics; `_general_purpose` does it on request.
for _provider in ("openai", "fakechatmodel"):
    register_harness_profile(_provider, HarnessProfile(general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)))


@dataclass(frozen=True)
class Resources:
    """What the environment provides for a build. The defaults are enough to check a definition."""

    tools: Registry = field(default_factory=lambda: TOOLS)
    checkpointer: Any = None
    store: Any = None  # holds the notes of deep agents that remember
    notes_namespace: tuple[str, ...] = ("local",)


def _settings(definition: Definition, own: ModelSettings | None) -> dict[str, Any]:
    """Settings of a subagent or node on top of those of the agent."""
    return definition.model_settings.model_dump(exclude_none=True) | (own.model_dump(exclude_none=True) if own else {})


def _model(definition: Definition, model_id: str, model_settings: dict[str, Any], other: str | None, visible: bool = False) -> BaseChatModel:
    """Model for middleware. What it writes is not the answer, so its tokens stay out of the stream."""
    model, _ = create_chat_model(other or model_id, model_settings)
    return model if visible else model.model_copy(update={"tags": ["nostream"]})


def _interrupts(loop: Loop) -> dict[str, Any]:
    gates: dict[str, Any] = {
        name: {"allowed_decisions": gate.allowed_decisions, **({"description": gate.description} if gate.description else {})}
        for name, gate in loop.interrupt_on.items()
    }
    if any(use.name == ASK_USER for use in loop.tools):
        gates[ASK_USER] = {"allowed_decisions": ["respond"]}
    return gates


def _response_schema(loop: Loop) -> dict[str, Any]:
    # The title becomes the name of the tool that the model calls.
    return {"title": "response", **loop.response_format.json_schema}


def _response_format(loop: Loop) -> Any:
    if not loop.response_format:
        return None
    return _STRATEGIES[loop.response_format.strategy](_response_schema(loop))


def _system_middleware(definition: Definition, context_window: int, agent: str | None = None) -> list[AgentMiddleware]:
    """Always added; a definition only sets the numbers."""
    return [
        ContextStatsMiddleware(context_window, agent),
        ModelCallLimitMiddleware(run_limit=definition.limits.max_model_calls),
        ToolCallLimitMiddleware(run_limit=definition.limits.max_tool_calls),
    ]


class _Loop:
    """The parts that an agent, a subagent and an agent node have in common."""

    def __init__(
        self, definition: Definition, loop: Loop, resources: Resources, *, model_id: str, skills: list[Skill], name: str | None
    ) -> None:
        model_settings = _settings(definition, loop.model_settings)
        self.model, self.spec = create_chat_model(model_id, model_settings)
        self.context = BuildContext(partial(_model, definition, model_id, model_settings))
        self.tools = resolve(resources.tools, loop.tools, self.context)
        self.skills = skills
        self.gates = _interrupts(loop)
        self.response_format = _response_format(loop)
        self.middleware = resolve(MIDDLEWARE, loop.middleware, self.context)
        self.middleware += _system_middleware(definition, self.spec.context_window, name)
        if loop.response_format:
            window = self.spec.context_window
            self.middleware.append(EnsureStructuredResponse(self.context.model(None), _response_schema(loop), loop.instructions, window, name))


def _skills(definition: Definition, names: list[str]) -> list[Skill]:
    return [s for s in definition.skills if s.name in names]


def _subagent(definition: Definition, spec: Subagent, parent_model: str, resources: Resources) -> dict[str, Any]:
    parts = _Loop(
        definition, spec, resources, model_id=spec.model or parent_model, skills=_skills(definition, spec.skills), name=spec.name
    )
    return {
        "name": spec.name,
        "description": spec.description,
        "system_prompt": spec.instructions,
        "model": parts.model,
        "tools": [*parts.tools, *([skill_tool(parts.skills)] if parts.skills else [])],
        "middleware": parts.middleware,
        # An explicit value also keeps a subagent from inheriting the gates of the main agent.
        "interrupt_on": parts.gates,
        **({"response_format": parts.response_format} if parts.response_format else {}),
    }


def _build_deep_agent(
    definition: Definition, options: DeepOptions, instructions: str, parts: _Loop, subagents: list[dict], resources: Resources
) -> CompiledStateGraph:
    """Skills are files in the agent state, see `initial_files`; the file system of the pod is never exposed."""
    backend: Any = StateBackend()
    if options.remember:
        notes = StoreBackend(namespace=lambda runtime: resources.notes_namespace, store=resources.store)
        backend = CompositeBackend(default=backend, routes={NOTES_ROOT: notes})
    # The skills of the definition stay as they are. The first match wins, so this rule comes first.
    permissions = [FilesystemPermission(operations=["write"], paths=[f"{SKILLS_ROOT}**"], mode="deny")]
    permissions += [FilesystemPermission(**rule.model_dump()) for rule in options.permissions if rule.paths]
    middleware = parts.middleware
    if options.file_tools is not None:
        middleware = [FilesystemMiddleware(backend=backend, tools=options.file_tools), *middleware]
    if options.general_purpose and not any(s["name"] == GENERAL_PURPOSE_SUBAGENT["name"] for s in subagents):
        own = _system_middleware(definition, parts.spec.context_window, GENERAL_PURPOSE_SUBAGENT["name"])
        skills = {"skills": [SKILLS_ROOT]} if parts.skills else {}
        subagents = [*subagents, {**GENERAL_PURPOSE_SUBAGENT, **skills, "middleware": own}]
    # The memory of the definition is fixed. As a memory file, the library would tell the agent to keep editing it.
    parts_of_prompt = [instructions, options.memory.strip(), NOTES_PROMPT if options.remember else ""]
    return create_deep_agent(
        parts.model,
        parts.tools,
        system_prompt="\n\n".join(part for part in parts_of_prompt if part),
        middleware=middleware,
        subagents=subagents,
        skills=[SKILLS_ROOT] if parts.skills else None,
        memory=[NOTES_FILE] if options.remember else None,
        permissions=permissions,
        backend=backend,
        interrupt_on=parts.gates or None,
        response_format=parts.response_format,
        context_schema=RunContext,
        checkpointer=resources.checkpointer,
    )


def _build_loop(
    definition: Definition,
    loop: Definition | AgentNode,
    resources: Resources,
    *,
    harness: Harness,
    instructions: str,
    subagents: list[Subagent],
    skills: list[Skill],
    name: str | None = None,
) -> CompiledStateGraph:
    model_id = loop.model or definition.model
    parts = _Loop(definition, loop, resources, model_id=model_id, skills=skills, name=name)
    specs = [_subagent(definition, spec, model_id, resources) for spec in subagents]
    if harness == "deep_agent":
        return _build_deep_agent(definition, loop.deep, instructions, parts, specs, resources)

    middleware = parts.middleware
    if specs:
        middleware = [SubAgentMiddleware(backend=StateBackend(), subagents=specs), *middleware]
    if not any(use.name == "summarization" for use in loop.middleware):
        middleware = [*resolve(MIDDLEWARE, [Use(name="summarization")], parts.context), *middleware]
    if parts.gates:
        middleware = [*middleware, HumanInTheLoopMiddleware(parts.gates)]
    return create_agent(
        parts.model,
        tools=[*parts.tools, *([skill_tool(skills)] if skills else [])],
        system_prompt=instructions,
        middleware=middleware,
        response_format=parts.response_format,
        context_schema=RunContext,
        checkpointer=resources.checkpointer,
    )


def initial_files(skills: list[Skill]) -> dict[str, Any]:
    """Skills in the layout that deep agents discover."""
    files = {}
    for skill in skills:
        # JSON strings are valid YAML, so quotes and line breaks in a description cannot break the front matter.
        front = f"---\nname: {skill.name}\ndescription: {json.dumps(skill.description)}\n---\n\n"
        files[f"{SKILLS_ROOT}{skill.name}/SKILL.md"] = create_file_data(front + skill.content)
    return files


def build_agent(definition: Definition, resources: Resources | None = None) -> CompiledStateGraph:
    resources = resources or Resources()
    if definition.kind != "flow":
        return _build_loop(
            definition,
            definition,
            resources,
            harness=definition.kind,
            instructions=definition.instructions,
            subagents=definition.subagents,
            skills=definition.skills,
        )
    return build_flow(
        definition,
        build_agent_node=partial(_build_node, definition, resources),
        router_settings=lambda node: _settings(definition, node.model_settings),
        tools=resources.tools,
        context=BuildContext(partial(_model, definition, definition.model, _settings(definition, None))),
        checkpointer=resources.checkpointer,
    )


def run_input(definition: Definition, text: str) -> dict[str, Any]:
    """State update that starts a run."""
    update: dict[str, Any] = {"messages": [HumanMessage(text)]}
    if definition.kind == "flow":
        update |= reset_state(definition)
    elif definition.kind == "deep_agent" and definition.skills:
        update["files"] = initial_files(definition.skills)
    return update


def _build_node(definition: Definition, resources: Resources, node: AgentNode) -> tuple[CompiledStateGraph, dict[str, Any]]:
    """The loop of a flow node and the extra state it starts with."""
    skills = _skills(definition, node.skills)
    agent = _build_loop(
        definition,
        node,
        # Only the flow itself stores checkpoints.
        Resources(tools=resources.tools, store=resources.store, notes_namespace=resources.notes_namespace),
        harness=node.harness,
        instructions="\n\n".join(part for part in (definition.instructions.strip(), node.instructions.strip()) if part),
        subagents=[s for s in definition.subagents if s.name in node.subagents],
        skills=skills,
        name=node.id,
    )
    return agent, {"files": initial_files(skills)} if node.harness == "deep_agent" and skills else {}
