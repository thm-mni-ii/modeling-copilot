"""Connected MCP servers with the list of their tools, see `mcp_servers.py`."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from pymongo import AsyncMongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError

from ..mcp_servers import McpServer, fetch_tools, mcp_registry
from ..persistence import MCP_SERVERS
from ..registry import Registry
from ..settings import Settings
from ..tools import TOOLS
from .errors import SessionError

log = logging.getLogger("orchestrator")
# Below the request timeout of the API, so that the editor shows the reason.
CONNECT_TIMEOUT_SECONDS = 8


def _root_cause(error: BaseException) -> BaseException:
    """The MCP client reports connection errors inside exception groups."""
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    return error


class McpStore:
    def __init__(self, settings: Settings) -> None:
        self._client = AsyncMongoClient(settings.mongodb_uri, tz_aware=True)
        self._servers = self._client[settings.agents_database][MCP_SERVERS]

    @staticmethod
    def _to_api(doc: dict[str, Any]) -> dict[str, Any]:
        tools = [{"name": t["name"], "title": t.get("title") or t["name"], "summary": t.get("description", "")} for t in doc["tools"]]
        stamps = {"refreshed_at": doc["refreshed_at"].isoformat(), "updated_at": doc["updated_at"].isoformat()}
        return {**doc["server"], "revision": doc["revision"], "tools": tools, **stamps, "updated_by": doc["updated_by"]}

    async def registry(self) -> Registry:
        """All tools a definition can use: from code and from enabled servers."""
        return TOOLS | mcp_registry(await self._servers.find().to_list())

    async def list(self) -> list[dict[str, Any]]:
        return [self._to_api(doc) for doc in await self._servers.find().sort("server.title", 1).to_list()]

    async def _fields(self, server: McpServer, actor: str) -> dict[str, Any]:
        """Connects before anything is stored: a saved server has worked at least once."""
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT_SECONDS):
                tools = await fetch_tools(server)
        except TimeoutError:
            raise SessionError(422, "mcp_unreachable", "The server did not answer in time") from None
        except Exception as error:
            cause = _root_cause(error)
            log.warning("MCP server %s: %r", server.id, cause)
            raise SessionError(422, "mcp_unreachable", f"The server could not list its tools: {cause}") from None
        now = datetime.now(timezone.utc)
        return {"server": server.model_dump(mode="json"), "tools": tools, "refreshed_at": now, "updated_at": now, "updated_by": actor}

    async def create(self, server: McpServer, actor: str) -> dict[str, Any]:
        doc = {"_id": server.id, "revision": 1, **await self._fields(server, actor)}
        try:
            await self._servers.insert_one(doc)
        except DuplicateKeyError:
            raise SessionError(409, "already_exists", f"MCP server '{server.id}' already exists") from None
        return self._to_api(doc)

    async def save(self, server: McpServer, revision: int, actor: str) -> dict[str, Any]:
        """Also reloads the tools. A server that is switched off can be saved while it is unreachable."""
        if server.enabled:
            fields = await self._fields(server, actor)
        else:
            fields = {"server": server.model_dump(mode="json"), "updated_at": datetime.now(timezone.utc), "updated_by": actor}
        doc = await self._servers.find_one_and_update(
            {"_id": server.id, "revision": revision}, {"$set": fields, "$inc": {"revision": 1}}, return_document=ReturnDocument.AFTER
        )
        if doc:
            return self._to_api(doc)
        if not await self._servers.find_one({"_id": server.id}, {"_id": 1}):
            raise SessionError(404, "not_found", f"MCP server '{server.id}' not found")
        raise SessionError(409, "conflict", f"MCP server '{server.id}' was changed in the meantime")

    async def close(self) -> None:
        await self._client.close()
