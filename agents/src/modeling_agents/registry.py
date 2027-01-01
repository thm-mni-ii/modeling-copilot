"""One way to offer building blocks: a name, texts for the editor, a configuration schema and a factory.

Tools come from code (`tools.py`) or from MCP servers (`mcp_servers.py`), middleware from `middleware/catalog.py`. The editor
renders the form of a block from its configuration schema, so a new block needs no change in the web application.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, ConfigDict, ValidationError


class Config(BaseModel):
    """Base of every configuration; also the configuration of a block without options.

    `title` and `description` of a field are its label and hint. Further hints for the form go to `json_schema_extra`:
    `{"options": "models"}` or `{"options": "tools"}` offers the catalog, `{"multiline": True}` a text area.
    """

    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True)
class BuildContext:
    """What a factory can use besides its own configuration."""

    # Model by id, None for the model of the agent. Its tokens stay out of the answer unless `visible` is set.
    model: Callable[..., BaseChatModel]


@dataclass(frozen=True)
class Component:
    name: str
    title: str
    summary: str
    create: Callable[[Any, BuildContext], Any]
    config: type[Config] = Config
    source: str | None = None  # title of the MCP server; None: built in
    input_schema: dict[str, Any] | None = None  # tools only: arguments of a call
    multiple: bool = False  # middleware only: may occur more than once in an agent

    def config_errors(self, config: dict[str, Any]) -> list[str]:
        try:
            self.config(**config)
        except ValidationError as error:
            return [f"{'.'.join(map(str, e['loc'])) or self.name}: {e['msg']}" for e in error.errors()]
        return []

    def build(self, config: dict[str, Any], context: BuildContext) -> Any:
        return self.create(self.config(**config), context)

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "summary": self.summary,
            "source": self.source,
            "config_schema": self.config.model_json_schema(),
            "input_schema": self.input_schema,
            "multiple": self.multiple,
        }


Registry = dict[str, Component]


def add(registry: Registry, component: Component) -> None:
    if component.name in registry:
        raise ValueError(f"'{component.name}' is registered twice")
    registry[component.name] = component


def resolve(registry: Registry, uses: list[Any], context: BuildContext) -> list[Any]:
    """Build the blocks that a definition uses, in its order."""
    unknown = [use.name for use in uses if use.name not in registry]
    if unknown:
        raise ValueError(f"Unknown: {', '.join(unknown)}. Available: {', '.join(sorted(registry))}")
    return [registry[use.name].build(use.config, context) for use in uses]
