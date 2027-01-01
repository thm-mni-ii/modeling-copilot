"""Agent definitions: plain data that the builder turns into a LangChain agent, a deep agent or a LangGraph flow.

The fields follow the parameters of `create_agent`, `create_deep_agent` and `StateGraph`. The schema accepts incomplete
drafts (empty instructions, dangling references); `checks.issues()` lists what still blocks publishing or running.

Titles and descriptions of `ModelSettings`, `Limits` and `NodePolicy` are the labels of the generated editor forms.
"""

import hashlib
import json
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .settings import Settings

DefinitionId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{1,59}$")]
# Also a tool argument and a graph node name, so it stays short and plain.
Name = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]
# Key of the graph state; a path may continue into an object ("result.score").
FieldName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
FieldPath = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}(\.[A-Za-z0-9_-]{1,60}){0,5}$")]
Title = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Text = Annotated[str, StringConstraints(max_length=20_000)]
Short = Annotated[str, StringConstraints(max_length=1_000)]

Harness = Literal["agent", "deep_agent"]
Decision = Literal["approve", "edit", "reject", "respond"]
FileTool = Literal["ls", "read_file", "write_file", "edit_file", "delete", "glob", "grep"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Limits(Strict):
    """Hard limits per run; the two call limits count per agent loop (main agent, node or subagent)."""

    max_model_calls: int = Field(default=12, ge=1, le=100, title="Modellaufrufe je Lauf", description="Zählt getrennt für Agent, Schritt und Subagent")
    max_tool_calls: int = Field(default=20, ge=1, le=200, title="Werkzeugaufrufe je Lauf", description="Zählt getrennt für Agent, Schritt und Subagent")
    max_steps: int = Field(default=25, ge=2, le=200, title="Schritte je Lauf", description="Nur Abläufe: beendet Schleifen")


class ModelSettings(Strict):
    """Standard parameters of LangChain chat models. None: the value of the agent, then the default of the model."""

    temperature: float | None = Field(default=None, ge=0, le=2, title="Temperatur", description="Niedrig: gleichmäßige Antworten, hoch: mehr Variation")
    top_p: float | None = Field(default=None, gt=0, le=1, title="Top P")
    max_tokens: int | None = Field(default=None, ge=1, le=100_000, title="Höchstens Token je Antwort")
    timeout: float | None = Field(default=None, ge=1, le=600, title="Zeitlimit je Aufruf in Sekunden")
    max_retries: int | None = Field(default=None, ge=0, le=10, title="Wiederholungen bei Verbindungsfehlern")
    seed: int | None = Field(default=None, title="Seed", description="Gleicher Wert, möglichst gleiche Antwort")
    stop: list[Annotated[str, StringConstraints(min_length=1, max_length=100)]] | None = Field(default=None, max_length=4, title="Stoppwörter", description="Die Antwort endet vor diesen Texten")


class Use(Strict):
    """A registered tool or middleware with its configuration, see `registry.py`."""

    name: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
    config: dict[str, Any] = Field(default_factory=dict)


class Interrupt(Strict):
    """Human in the loop for one tool: what the person may decide before it runs."""

    allowed_decisions: list[Decision] = Field(default=["approve", "reject"], min_length=1, max_length=4)
    description: Short = ""


class ResponseFormat(Strict):
    """Structured output as JSON schema of an object."""

    strategy: Literal["auto", "tool", "provider"] = "auto"
    json_schema: dict[str, Any] = Field(default_factory=dict)


class FileRule(Strict):
    """Access rule of a deep agent for its virtual files; the first match wins."""

    operations: list[Literal["read", "write"]] = Field(default=["read", "write"], min_length=1, max_length=2)
    paths: list[Annotated[str, StringConstraints(pattern=r"^/", max_length=200)]] = Field(default_factory=list, max_length=20)
    mode: Literal["allow", "deny", "interrupt"] = "allow"


class DeepOptions(Strict):
    """What only `create_deep_agent` knows. The files are virtual: they live in the session, never in the pod."""

    general_purpose: bool = True  # a subagent with the tools and instructions of the agent itself
    file_tools: list[FileTool] | None = None  # None: all
    memory: Text = ""  # knowledge that is always part of the prompt
    remember: bool = False  # the agent keeps notes per user across sessions
    permissions: list[FileRule] = Field(default_factory=list, max_length=20)


class Loop(Strict):
    """What every model loop has: the agent itself, a subagent and an agent node."""

    instructions: Text = ""
    model: str | None = None  # None: same model as the agent
    model_settings: ModelSettings = Field(default_factory=ModelSettings)
    tools: list[Use] = Field(default_factory=list, max_length=50)
    middleware: list[Use] = Field(default_factory=list, max_length=20)  # in this order around the model and tools
    interrupt_on: dict[str, Interrupt] = Field(default_factory=dict, max_length=50)
    response_format: ResponseFormat | None = None


class Skill(Strict):
    name: Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=40)]  # Agent Skills format
    description: Short = ""
    content: Text = ""


class Subagent(Loop):
    name: Name
    description: Short = ""
    skills: list[Name] = Field(default_factory=list, max_length=20)


class StateField(Strict):
    """A value that the steps of a flow share."""

    name: FieldName
    type: Literal["text", "number", "boolean", "list", "object"] = "text"
    description: Short = ""
    append: bool = False  # collect every written value in a list; needed when parallel steps write the same field
    keep: bool = False  # survives the run; otherwise every message starts with an empty field


class NodePolicy(Strict):
    """LangGraph execution policy of a node."""

    timeout: float | None = Field(default=None, ge=1, le=600, title="Zeitlimit je Versuch in Sekunden")
    max_attempts: int = Field(default=1, ge=1, le=10, title="Versuche", description="Wiederholt den Schritt bei Verbindungs- und Serverfehlern")
    initial_interval: float = Field(default=0.5, ge=0, le=60, title="Wartezeit vor dem zweiten Versuch in Sekunden")
    backoff_factor: float = Field(default=2, ge=1, le=10, title="Faktor für jede weitere Wartezeit")
    defer: bool = Field(default=False, title="Auf alle parallelen Schritte warten", description="Der Schritt läuft erst, wenn kein anderer mehr offen ist")


class NodeBase(Strict):
    id: Name
    title: Title = ""


class WorkNode(NodeBase):
    """A node that does something and passes on. Several successors run in parallel; none ends this branch."""

    writes: FieldName | None = None  # state field for the result
    next: list[Name] = Field(default_factory=list, max_length=10)
    on_error: Name | None = None  # None: an error ends the run
    policy: NodePolicy = Field(default_factory=NodePolicy)


class AgentNode(WorkNode, Loop):
    """One agent loop. Without `writes` its answer goes to the user. Subagents and skills are names in the definition."""

    type: Literal["agent"] = "agent"
    harness: Harness = "agent"
    subagents: list[Name] = Field(default_factory=list, max_length=10)
    skills: list[Name] = Field(default_factory=list, max_length=20)
    deep: DeepOptions = Field(default_factory=DeepOptions)
    reads: list[FieldPath] = Field(default_factory=list, max_length=20)


class Argument(Strict):
    """A fixed value, or the content of a state field."""

    field: FieldPath | None = None
    value: Any = None


class ToolNode(WorkNode):
    """Calls one tool without a model."""

    type: Literal["tool"] = "tool"
    tool: Use | None = None
    arguments: dict[str, Argument] = Field(default_factory=dict, max_length=50)


class Condition(Strict):
    field: FieldPath
    operator: Literal["equals", "not_equals", "greater", "less", "contains", "empty", "not_empty"] = "equals"
    value: str | float | bool | None = None


class Branch(Strict):
    name: Name
    description: Short = ""
    target: Name | None = None
    condition: Condition | None = None


class RouterNode(NodeBase):
    """Picks a branch: by one model call, or by the first rule that matches.

    `fallback` is used when no branch fits, and also ends loops after `max_visits` per run.
    """

    type: Literal["router"] = "router"
    decide_by: Literal["model", "rules"] = "model"
    instructions: Text = ""
    model: str | None = None
    model_settings: ModelSettings = Field(default_factory=ModelSettings)
    reads: list[FieldPath] = Field(default_factory=list, max_length=20)
    branches: list[Branch] = Field(default_factory=list, max_length=10)
    fallback: Name | None = None
    max_visits: int = Field(default=3, ge=1, le=20)


class InputNode(NodeBase):
    """Asks the user and waits; the answer continues the same run."""

    type: Literal["input"] = "input"
    question: Short = ""
    writes: FieldName | None = None
    next: list[Name] = Field(default_factory=list, max_length=10)


Node = Annotated[AgentNode | ToolNode | RouterNode | InputNode, Field(discriminator="type")]


class Flow(Strict):
    entry: Name | None = None
    state: list[StateField] = Field(default_factory=list, max_length=30)
    nodes: list[Node] = Field(default_factory=list, max_length=30)


class Definition(Loop):
    """In a flow, `instructions` precede those of every agent node; model and settings are the defaults of the nodes."""

    id: DefinitionId
    version: int = 0  # 0: draft
    title: Title = ""
    description: Short = ""
    kind: Literal["agent", "deep_agent", "flow"] = "agent"
    subagents: list[Subagent] = Field(default_factory=list, max_length=10)
    skills: list[Skill] = Field(default_factory=list, max_length=20)
    deep: DeepOptions = Field(default_factory=DeepOptions)
    flow: Flow = Field(default_factory=Flow)
    limits: Limits = Field(default_factory=Limits)


def targets(node: AgentNode | ToolNode | RouterNode | InputNode) -> list[str | None]:
    """Possible successors of a node; None is the end of the flow."""
    if node.type == "router":
        return [*(b.target for b in node.branches), node.fallback]
    return [*(node.next or [None]), *([node.on_error] if node.type != "input" and node.on_error else [])]


def load_definition(definition_id: str) -> Definition:
    path = Settings.from_env().definitions_dir / f"{definition_id}.yaml"
    if not path.is_file():
        raise ValueError(f"Unknown definition '{definition_id}' ({path})")
    definition = Definition(**yaml.safe_load(path.read_text(encoding="utf-8")))
    if definition.id != definition_id:
        raise ValueError(f"Definition file '{path.name}' has mismatching id '{definition.id}'")
    return definition


def load_shipped_definitions() -> list[Definition]:
    return [load_definition(path.stem) for path in sorted(Settings.from_env().definitions_dir.glob("*.yaml"))]


def _hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def definition_hash(definition: Definition) -> str:
    return _hash(definition.model_dump(mode="json"))


def content_hash(definition: Definition) -> str:
    """Hash without the version number: tells whether a draft differs from a published version."""
    return _hash(definition.model_dump(mode="json", exclude={"version"}))
