"""Editable drafts and immutable published versions of agent definitions."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, AsyncMongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError

from langgraph.store.memory import InMemoryStore

from ..builder import Resources, build_agent
from ..checks import issues
from ..definitions import Definition, Limits, ModelSettings, NodePolicy, content_hash, definition_hash, load_shipped_definitions
from ..middleware.catalog import MIDDLEWARE
from ..models import model_catalog
from ..registry import Registry
from ..settings import Settings
from .errors import SessionError
from .mcp_store import McpStore


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def catalog(tools: Registry) -> dict[str, Any]:
    """What the editor can choose from, and the schemas of its generated forms."""
    return {
        "models": model_catalog(),
        "tools": [tool.describe() for tool in tools.values()],
        "middleware": [entry.describe() for entry in MIDDLEWARE.values()],
        "schemas": {
            "model_settings": ModelSettings.model_json_schema(),
            "limits": Limits.model_json_schema(),
            "policy": NodePolicy.model_json_schema(),
        },
    }


def check(definition: Definition, tools: Registry) -> list[dict[str, str]]:
    models = {m["id"]: m["available"] for m in model_catalog()}
    return issues(definition, tools=tools, middleware=MIDDLEWARE, models=models)


async def check_runnable(definition: Definition, tools: Registry) -> list[dict[str, str]]:
    """Static checks, then the real build: what passes here also starts in a session pod."""
    found = check(definition, tools)
    if not found:
        try:
            await asyncio.to_thread(build_agent, definition, Resources(tools=tools, store=InMemoryStore()))
        except Exception as error:
            found.append({"code": "build_failed", "where": "general", "detail": f"{type(error).__name__}: {error}"})
    return found


def require_runnable(found: list[dict[str, str]]) -> None:
    if found:
        listed = "; ".join(f"{i['where']}: {i['code']} {i['detail']}".strip() for i in found)
        raise SessionError(422, "invalid_definition", f"The definition cannot run yet: {listed}")


class DefinitionStore:
    """Collections `agent_definitions` (one document with the draft) and `agent_definition_versions`.

    `revision` guards every change: two open editors cannot overwrite each other silently.
    """

    def __init__(self, settings: Settings, mcp: McpStore) -> None:
        self._mcp = mcp
        self._client = AsyncMongoClient(settings.mongodb_uri, tz_aware=True)
        db = self._client[settings.agents_database]
        self._definitions = db["agent_definitions"]
        self._versions = db["agent_definition_versions"]

    async def prepare(self) -> None:
        """Indexes, and the shipped definitions on first start. Later edits in the editor are never overwritten."""
        await self._versions.create_index([("definition_id", ASCENDING), ("version", ASCENDING)], unique=True)
        for definition in load_shipped_definitions():
            if await self._definitions.find_one({"_id": definition.id}, {"_id": 1}):
                continue
            first = definition.model_copy(update={"version": 1})
            try:
                await self._insert_version(first, "system")
            except DuplicateKeyError:
                pass  # a previous start stopped between the two inserts
            await self._definitions.insert_one({**self._new_document(definition, "system"), "active_version": 1})

    @staticmethod
    def _draft(definition: Definition) -> dict[str, Any]:
        return definition.model_dump(mode="json", exclude={"id", "version"})

    def _new_document(self, definition: Definition, actor: str) -> dict[str, Any]:
        now = _now()
        return {
            "_id": definition.id,
            "draft": self._draft(definition),
            "revision": 1,
            "active_version": None,
            "archived": False,
            "created_at": now,
            "updated_at": now,
            "updated_by": actor,
        }

    async def _insert_version(self, definition: Definition, actor: str) -> None:
        await self._versions.insert_one(
            {
                "_id": f"{definition.id}@{definition.version}",
                "definition_id": definition.id,
                "version": definition.version,
                "definition": definition.model_dump(mode="json"),
                "hash": definition_hash(definition),
                "content_hash": content_hash(definition),
                "published_at": _now(),
                "published_by": actor,
            }
        )

    async def _get(self, definition_id: str) -> dict[str, Any]:
        doc = await self._definitions.find_one({"_id": definition_id})
        if not doc:
            raise SessionError(404, "not_found", f"Definition '{definition_id}' not found")
        return doc

    async def _update(self, definition_id: str, revision: int, fields: dict[str, Any], actor: str) -> dict[str, Any]:
        doc = await self._definitions.find_one_and_update(
            {"_id": definition_id, "revision": revision},
            {"$set": {**fields, "updated_at": _now(), "updated_by": actor}, "$inc": {"revision": 1}},
            return_document=ReturnDocument.AFTER,
        )
        if doc:
            return doc
        await self._get(definition_id)
        raise SessionError(409, "conflict", f"Definition '{definition_id}' was changed in the meantime")

    @staticmethod
    def _as_draft(doc: dict[str, Any]) -> Definition:
        return Definition(id=doc["_id"], **doc["draft"])

    async def _detail(self, doc: dict[str, Any], tools: Registry | None = None) -> dict[str, Any]:
        draft = self._as_draft(doc)
        versions = await self._versions.find({"definition_id": doc["_id"]}, {"definition": 0}).sort("version", -1).to_list()
        active = next((v for v in versions if v["version"] == doc["active_version"]), None)
        return {
            "id": doc["_id"],
            "draft": draft.model_dump(mode="json"),
            "revision": doc["revision"],
            "active_version": doc["active_version"],
            # Published content equals the draft: nothing to publish.
            "unpublished_changes": not active or active["content_hash"] != content_hash(draft),
            "archived": doc["archived"],
            "updated_at": _iso(doc["updated_at"]),
            "updated_by": doc["updated_by"],
            "issues": check(draft, tools or await self._mcp.registry()),
            "versions": [
                {"version": v["version"], "published_at": _iso(v["published_at"]), "published_by": v["published_by"]}
                for v in versions
            ],
        }

    async def list(self) -> list[dict[str, Any]]:
        """Everything the administration needs for its overview."""
        docs = await self._definitions.find().sort("updated_at", -1).to_list()
        tools = await self._mcp.registry()
        return [await self._detail(doc, tools) for doc in docs]

    async def list_published(self) -> list[dict[str, Any]]:
        docs = await self._definitions.find({"archived": False, "active_version": {"$ne": None}}).to_list()
        active = await self._versions.find({"_id": {"$in": [f"{d['_id']}@{d['active_version']}" for d in docs]}}).to_list()
        entries = [
            {"id": v["definition_id"], "version": v["version"], **{k: v["definition"][k] for k in ("title", "description")}}
            for v in active
        ]
        return sorted(entries, key=lambda entry: entry["title"].casefold())

    async def get(self, definition_id: str) -> dict[str, Any]:
        return await self._detail(await self._get(definition_id))

    async def create(self, definition: Definition, actor: str) -> dict[str, Any]:
        doc = self._new_document(definition, actor)
        try:
            await self._definitions.insert_one(doc)
        except DuplicateKeyError:
            raise SessionError(409, "already_exists", f"Definition '{definition.id}' already exists") from None
        return await self._detail(doc)

    async def save_draft(self, definition: Definition, revision: int, actor: str) -> dict[str, Any]:
        doc = await self._update(definition.id, revision, {"draft": self._draft(definition)}, actor)
        return await self._detail(doc)

    async def publish(self, definition_id: str, revision: int, actor: str) -> dict[str, Any]:
        doc = await self._get(definition_id)
        if doc["revision"] != revision:
            raise SessionError(409, "conflict", f"Definition '{definition_id}' was changed in the meantime")
        latest = await self._versions.find_one({"definition_id": definition_id}, sort=[("version", -1)])
        definition = self._as_draft(doc).model_copy(update={"version": latest["version"] + 1 if latest else 1})
        require_runnable(await check_runnable(definition, await self._mcp.registry()))
        try:
            await self._insert_version(definition, actor)
        except DuplicateKeyError:
            raise SessionError(409, "conflict", f"Definition '{definition_id}' was just published") from None
        return await self._detail(
            await self._update(definition_id, revision, {"active_version": definition.version}, actor)
        )

    async def version(self, definition_id: str, version: int) -> Definition:
        doc = await self._versions.find_one({"_id": f"{definition_id}@{version}"})
        if not doc:
            raise SessionError(404, "not_found", f"Version {version} of definition '{definition_id}' not found")
        return Definition(**doc["definition"])

    async def activate(self, definition_id: str, version: int, revision: int, actor: str) -> dict[str, Any]:
        await self.version(definition_id, version)
        return await self._detail(await self._update(definition_id, revision, {"active_version": version}, actor))

    async def set_archived(self, definition_id: str, archived: bool, revision: int, actor: str) -> dict[str, Any]:
        return await self._detail(await self._update(definition_id, revision, {"archived": archived}, actor))

    async def for_session(self, definition_id: str, *, draft: bool) -> Definition:
        """The published version for users, or the saved draft for a test from the editor."""
        doc = await self._get(definition_id)
        if draft:
            definition = self._as_draft(doc)
            require_runnable(await check_runnable(definition, await self._mcp.registry()))
            return definition
        if doc["archived"] or doc["active_version"] is None:
            raise SessionError(422, "invalid_request", f"Definition '{definition_id}' is not published")
        return await self.version(definition_id, doc["active_version"])

    async def close(self) -> None:
        await self._client.close()
