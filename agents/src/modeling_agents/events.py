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

    async def last_of(self, session_id: str, types: list[str]) -> dict[str, Any] | None:
        return await self._events.find_one({"session_id": session_id, "type": {"$in": types}}, sort=[("seq", -1)])

    async def item_ids(self, session_id: str, run_id: str) -> set[str]:
        query = {"session_id": session_id, "data.run_id": run_id, "type": {"$in": ["message", "tool_call"]}}
        return {e["data"]["id"] async for e in self._events.find(query)}

    async def run_usage(self, session_id: str, run_id: str) -> dict[str, Any]:
        """Model calls and tokens of a run, also across the pauses of a run that waited for input."""
        query = {"session_id": session_id, "type": "context_snapshot", "data.run_id": run_id}
        snapshots = [e["data"] async for e in self._events.find(query)]
        exact = [s for s in snapshots if s["exact"]]
        return {
            "model_calls": len(snapshots),
            "input_tokens": sum(s["used"] for s in exact) if exact else None,
            "output_tokens": sum(s["output_tokens"] or 0 for s in exact) if exact else None,
        }

    async def append(self, session_id: str, seq: int, type: str, data: dict[str, Any]) -> None:
        await self._events.insert_one(
            {"session_id": session_id, "seq": seq, "type": type, "data": data, "ts": datetime.now(timezone.utc)}
        )

    async def list_after(self, session_id: str, after_seq: int) -> list[dict[str, Any]]:
        cursor = self._events.find({"session_id": session_id, "seq": {"$gt": after_seq}}, {"_id": 0}).sort("seq", 1)
        return await cursor.to_list()

    async def close(self) -> None:
        await self._client.close()
