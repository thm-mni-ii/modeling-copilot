"""Tools from code. `add_tool` offers a tool as it is, `tool_factory` one that the editor can configure.

Every tool works for agents, subagents and as a step of a flow. It reads the user's open work from
`runtime.context`; keep that data untrusted and never use it for permission decisions.
"""

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool, tool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field

from .context import RunContext
from .definitions import Skill
from .registry import BuildContext, Component, Config, Registry, add

TOOLS: Registry = {}


def input_schema(entry: BaseTool) -> dict[str, Any]:
    """Arguments that the caller fills in, without injected ones."""
    return convert_to_openai_tool(entry)["function"]["parameters"]


def add_tool(entry: BaseTool, title: str, summary: str) -> BaseTool:
    add(TOOLS, Component(entry.name, title, summary, lambda config, context: entry, input_schema=input_schema(entry)))
    return entry


def tool_factory(title: str, summary: str, config: type[Config]) -> Callable:
    """Decorator for a function `(config, context) -> tool`. Its default configuration must be valid."""

    def register(create: Callable[[Any, BuildContext], BaseTool]) -> Callable:
        sample = create(config(), None)
        add(TOOLS, Component(sample.name, title, summary, create, config, input_schema=input_schema(sample)))
        return create

    return register


@tool
def get_task(runtime: ToolRuntime[RunContext]) -> str:
    """Return the text of the modeling task the user is working on."""
    context = runtime.context
    return (context and context.task) or "No task is assigned to the open model."


@tool
def get_diagram(runtime: ToolRuntime[RunContext]) -> str:
    """Return the user's current diagram: elements with id, type, label and parent, and the connections between them."""
    context = runtime.context
    if not context or not context.diagram:
        return "No diagram is open."
    return json.dumps(context.diagram, ensure_ascii=False)


@tool
def ask_user(question: str) -> str:
    """Ask the user one short question and wait for the answer. Use it only when you cannot continue without it."""
    # The approval middleware answers this call with the user's reply, so the body never runs.
    raise RuntimeError("ask_user needs the approval middleware")


ASK_USER = ask_user.name

add_tool(get_diagram, "Diagramm lesen", "Elemente und Verbindungen des geöffneten Modells, auch ungespeicherte")
add_tool(get_task, "Aufgabe lesen", "Text der Aufgabe, die zum geöffneten Modell gehört")
add_tool(ask_user, "Rückfrage stellen", "Der Agent stellt eine Frage und wartet auf die Antwort")


class TimeConfig(Config):
    timezone: Literal["Europe/Berlin", "UTC"] = Field(default="Europe/Berlin", title="Zeitzone")


@tool_factory("Uhrzeit", "Aktuelles Datum und aktuelle Uhrzeit", TimeConfig)
def _current_time(config: TimeConfig, context: BuildContext) -> BaseTool:
    def get_current_time() -> str:
        """Return the current date and time as an ISO 8601 timestamp."""
        return datetime.now(ZoneInfo(config.timezone)).isoformat(timespec="seconds")

    return tool(get_current_time)


def skill_tool(skills: list[Skill]) -> BaseTool:
    """Progressive disclosure: the model sees names and descriptions and loads the text when it needs it."""
    contents = {skill.name: skill.content for skill in skills}

    def load_skill(name: str) -> str:
        return contents.get(name) or f"Unknown skill '{name}'. Available: {', '.join(contents)}"

    listing = "\n".join(f"- {skill.name}: {skill.description}" for skill in skills)
    return StructuredTool.from_function(
        load_skill, description=f"Load the instructions of a skill before you apply it. Available skills:\n{listing}"
    )
