"""Tools of MCP servers (Model Context Protocol), the standard source for tools that are not part of this code.

An administrator connects a server once. The list of its tools is stored, so a definition can be checked and built
without a connection, and a server cannot change a tool description unnoticed. Each call opens its own connection.
"""

import os
import re
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.sessions import create_session
from langchain_mcp_adapters.tools import convert_mcp_tool_to_langchain_tool
from mcp.types import Tool
from pydantic import Field, StringConstraints, field_validator

from .definitions import Short, Strict, Title
from .registry import Component, Registry

ServerId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9]{1,19}$")]  # prefix of every tool name
# Only variables with this prefix: a header must not be able to send other credentials of the pod to a server.
_SECRET = re.compile(r"\$\{(MCP_[A-Z0-9_]+)\}")
_TIMEOUT_SECONDS = 20


class McpServer(Strict):
    id: ServerId
    title: Title
    description: Short = ""
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
    transport: Literal["streamable_http", "sse"] = "streamable_http"
    headers: dict[Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{1,80}$")], str] = Field(default_factory=dict, max_length=10)
    enabled: bool = True

    @field_validator("url")
    @classmethod
    def http_without_credentials(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("The address must start with http:// or https://")
        if parts.username or parts.password:
            raise ValueError("The address must not contain credentials")
        return value

    @field_validator("headers")
    @classmethod
    def only_references(cls, value: dict[str, str]) -> dict[str, str]:
        for name, content in value.items():
            if not _SECRET.search(content) or len(content) > 300:
                raise ValueError(f"Header '{name}' must refer to a secret, for example 'Bearer ${{MCP_TOKEN}}'")
        return value


def _connection(server: McpServer) -> dict[str, Any]:
    missing = sorted({key for value in server.headers.values() for key in _SECRET.findall(value) if key not in os.environ})
    if missing:
        raise ValueError(f"MCP server '{server.id}' needs the secret(s) {', '.join(missing)}")
    headers = {name: _SECRET.sub(lambda match: os.environ[match[1]], value) for name, value in server.headers.items()}
    return {"transport": server.transport, "url": server.url, "headers": headers, "timeout": _TIMEOUT_SECONDS}


async def fetch_tools(server: McpServer) -> list[dict[str, Any]]:
    async with create_session(_connection(server)) as session:
        await session.initialize()
        tools, cursor = [], None
        while True:
            page = await session.list_tools(cursor=cursor)
            tools += page.tools
            cursor = page.nextCursor
            if not cursor:
                return [entry.model_dump(mode="json", by_alias=True, exclude_none=True) for entry in tools]


def _component(server: McpServer, entry: Tool) -> Component:
    name = re.sub(r"[^a-zA-Z0-9_-]", "_", f"{server.id}__{entry.name}")[:64]

    def create(config: Any, context: Any) -> BaseTool:
        tool = convert_mcp_tool_to_langchain_tool(None, entry, connection=_connection(server))
        tool.name = name  # the call still uses the name on the server
        return tool

    summary = (entry.description or "").strip()
    title = entry.title or entry.name
    return Component(name, title, summary, create, source=server.title, input_schema=entry.inputSchema)


def mcp_registry(documents: list[dict[str, Any]]) -> Registry:
    """Tools of all enabled servers, from their stored documents."""
    registry: Registry = {}
    for document in documents:
        server = McpServer(**document["server"])
        if server.enabled:
            registry |= {c.name: c for c in (_component(server, Tool(**entry)) for entry in document["tools"])}
    return registry
