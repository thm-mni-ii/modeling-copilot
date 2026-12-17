from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, AsyncMongoClient

from .settings import Settings


class EventStore:
    """Append-only event log per session (collection `agent_events`)."""

    def __init__(self, settings: Settings) -> None:
        self._client = AsyncMongoClient(settings.mongodb_uri, tz_aware=True)
        self._events = self._client[settings.agents_database]["agent_events"]

    async def ensure_indexes(self) -> None:
        await self._events.create_index([("session_id", ASCENDING), ("seq", ASCENDING)], unique=True)

    async def last_seq(self, session_id: str) -> int:
        last = await self._events.find_one({"session_id": session_id}, sort=[("seq", -1)])
        return last["seq"] if last else 0

    async def append(self, session_id: str, seq: int, type: str, data: dict[str, Any]) -> None:
        await self._events.insert_one(
            {"session_id": session_id, "seq": seq, "type": type, "data": data, "ts": datetime.now(timezone.utc)}
        )

    async def list_after(self, session_id: str, after_seq: int) -> list[dict[str, Any]]:
        cursor = self._events.find({"session_id": session_id, "seq": {"$gt": after_seq}}, {"_id": 0}).sort("seq", 1)
        return await cursor.to_list()

    async def close(self) -> None:
        await self._client.close()
