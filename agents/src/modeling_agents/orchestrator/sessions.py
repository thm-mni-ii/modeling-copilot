from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, AsyncMongoClient, ReturnDocument

from ..definitions import Definition, definition_hash
from ..settings import Settings


def _now() -> datetime:
    return datetime.now(timezone.utc)


def to_api(doc: dict[str, Any]) -> dict[str, Any]:
    out = {("id" if k == "_id" else k): (v.isoformat() if isinstance(v, datetime) else v) for k, v in doc.items()}
    return out


class SessionStore:
    """Session documents (collection `agent_sessions`); every transition is one conditional update."""

    def __init__(self, settings: Settings) -> None:
        self._client = AsyncMongoClient(settings.mongodb_uri, tz_aware=True)
        db = self._client[settings.agents_database]
        self._sessions = db["agent_sessions"]
        self.events = db["agent_events"]
        self._image = settings.agents_image

    async def ensure_indexes(self) -> None:
        await self._sessions.create_index([("owner_id", ASCENDING), ("created_at", ASCENDING)])

    async def create(self, owner_id: str, definition: Definition, test: bool) -> dict[str, Any]:
        now = _now()
        doc = {
            "_id": str(uuid.uuid4()),
            "owner_id": owner_id,
            "status": "starting",
            "test": test,  # started from the definition editor
            "definition": definition.model_dump(mode="json"),
            "definition_hash": definition_hash(definition),
            "runtime_image": self._image,
            "pod_name": None,
            "error": None,
            "created_at": now,
            "updated_at": now,
            "last_activity_at": now,
        }
        await self._sessions.insert_one(doc)
        return doc

    async def get(self, session_id: str) -> dict[str, Any] | None:
        return await self._sessions.find_one({"_id": session_id})

    async def list(self, owner_id: str, include_archived: bool = False) -> list[dict[str, Any]]:
        query: dict[str, Any] = {"owner_id": owner_id, "test": {"$ne": True}}
        if not include_archived:
            query["status"] = {"$ne": "archived"}
        return await self._sessions.find(query).sort("created_at", ASCENDING).to_list()

    async def transition(self, session_id: str, allowed_from: list[str], to: str, **fields: Any) -> dict[str, Any] | None:
        """Returns the updated document, or None if the session is not in one of `allowed_from`."""
        return await self._sessions.find_one_and_update(
            {"_id": session_id, "status": {"$in": allowed_from}},
            {"$set": {"status": to, "updated_at": _now(), **fields}},
            return_document=ReturnDocument.AFTER,
        )

    async def list_by_status(self, statuses: list[str]) -> list[dict[str, Any]]:
        return await self._sessions.find({"status": {"$in": statuses}}).to_list()

    async def touch(self, session_id: str, last_activity_at: datetime) -> None:
        await self._sessions.update_one({"_id": session_id}, {"$set": {"last_activity_at": last_activity_at}})

    async def close(self) -> None:
        await self._client.close()
