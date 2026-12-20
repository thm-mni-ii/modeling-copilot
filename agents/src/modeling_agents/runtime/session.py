import asyncio
import sys
import traceback
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from ..builder import build_agent
from ..definitions import Definition, definition_hash
from ..events import EventStore
from ..persistence import create_checkpointer
from ..settings import Settings
from ..tutor_context import TutorContext
from langgraph.types import Command
from ..tutor_response import tutor_message_event
from ..tracing import run_config, user_context
from .tutor_output import publish_tutor_output

TRANSIENT = {"message_delta", "pong", "ready", "error"}


def _iso(ts: datetime) -> str:
    return ts.isoformat()


class SessionRuntime:
    """Serves exactly one session: agent, event log, connected sockets, one active run."""

    def __init__(
        self, settings: Settings, definition: Definition, owner_id: str | None = None, callbacks: list[Any] | None = None
    ) -> None:
        if not settings.session_id:
            raise ValueError("SESSION_ID is required to run the session server")
        self.session_id = settings.session_id
        self.definition = definition
        self.owner_id = owner_id
        self.callbacks = callbacks or []
        self.definition_hash = definition_hash(definition)
        self.events = EventStore(settings)
        if definition.memory and definition.memory.enabled and not owner_id:
            raise ValueError("Persistent learner memory requires an authenticated owner.")
        self.learner_memory = None
        if definition.policy or definition.subagents or definition.memory:
            from ..mongo_learner_memory import MongoLearnerMemory
            self.learner_memory = MongoLearnerMemory.from_settings(settings)
        self.agent = build_agent(definition, checkpointer=create_checkpointer(settings),
                                 learner_id=("thm:" + owner_id) if owner_id else None,
                                 learner_memory=self.learner_memory)
        self.config = {"configurable": {"thread_id": self.session_id}}
        self.seq = 0
        self.sockets: set[WebSocket] = set()
        self.run_task: asyncio.Task | None = None
        self.run_state = "idle"
        self.last_activity_at = datetime.now(timezone.utc)
        # Serializes seq assignment, persistence and broadcast with socket attach + replay.
        self.lock = asyncio.Lock()

    async def init(self) -> None:
        await self.events.ensure_indexes()
        self.seq = await self.events.last_seq(self.session_id)

    def envelope(self, type: str, data: dict[str, Any], seq: int | None, ts: datetime | None = None) -> dict[str, Any]:
        return {"v": 1, "type": type, "seq": seq, "ts": _iso(ts or datetime.now(timezone.utc)), "data": data}

    async def _send(self, socket: WebSocket, message: dict[str, Any]) -> None:
        try:
            await socket.send_json(message)
        except Exception:
            self.sockets.discard(socket)

    async def send_to(self, socket: WebSocket, type: str, data: dict[str, Any]) -> None:
        await self._send(socket, self.envelope(type, data, None))

    async def emit(self, type: str, data: dict[str, Any], persist: bool = True) -> None:
        self.last_activity_at = datetime.now(timezone.utc)
        if persist and type in TRANSIENT:
            raise ValueError(f"Event '{type}' must not be persisted")
        async with self.lock:
            if persist:
                self.seq += 1
                await self.events.append(self.session_id, self.seq, type, data)
                message = self.envelope(type, data, self.seq)
            else:
                message = self.envelope(type, data, None)
            for socket in list(self.sockets):
                await self._send(socket, message)

    async def attach(self, socket: WebSocket, after_seq: int, ready: dict[str, Any]) -> None:
        """Send ready + stored events, then register for live events; the lock keeps the order gap-free."""
        async with self.lock:
            await self._send(socket, self.envelope("ready", {**ready, "last_seq": self.seq}, None))
            for event in await self.events.list_after(self.session_id, after_seq):
                await self._send(socket, self.envelope(event["type"], event["data"], event["seq"], event["ts"]))
            self.sockets.add(socket)

    def status(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "run_state": self.run_state,
            "connections": len(self.sockets),
            "last_activity_at": _iso(self.last_activity_at),
        }

    async def start_run(self, text: str, socket: WebSocket, *, tutor_context: TutorContext | None = None) -> None:
        # Trusted programmatic input only. The existing browser endpoint still
        # accepts text; it cannot label arbitrary student claims as educator evidence.
        if tutor_context is not None:
            if self.definition.tutoring is None:
                raise ValueError("Structured learning context requires a tutor definition.")
            tutor_context = TutorContext.model_validate(tutor_context.model_dump(mode="json"))
        # Checked and set before the first await, so two messages cannot both start a run.
        if self.run_state in {"running", "resuming", "waiting_approval"}:
            await self.send_to(socket, "error", {"code": "run_in_progress"})
            return
        self.run_state = "running"
        run_id = str(uuid.uuid4())
        await self.emit("user_message", {"run_id": run_id, "text": text})
        await self.emit("run_started", {"run_id": run_id})
        await self.emit("session_status", {"run_state": "running"})
        self.run_task = asyncio.create_task(self._run(run_id, text, tutor_context))

    async def _run(self, run_id: str, text: str, tutor_context: TutorContext | None = None) -> None:
        snapshots: list[dict[str, Any]] = []
        tutor_response_received = False
        try:
            inputs = text if isinstance(text, Command) else {"messages": [HumanMessage(text)]}
            governed = bool(self.definition.policy or self.definition.subagents or self.definition.memory)
            fresh_draft = False
            if tutor_context is not None:
                if self.definition.tutoring is None:
                    raise ValueError("Structured learning context requires a tutor definition.")
                inputs["tutor_context"] = TutorContext.model_validate(
                    tutor_context.model_dump(mode="json")
                ).model_dump(mode="json")
            with user_context(self.owner_id):
                async for part in self.agent.astream(
                    inputs,
                    run_config(self.config, self.callbacks, self.session_id, self.owner_id),
                    stream_mode=["messages", "custom", "updates"],
                    version="v2",
                ):
                    if part["type"] == "updates":
                        fresh_draft = fresh_draft or any(isinstance(v, dict) and v.get("structured_response") is not None for v in part["data"].values())
                    if await self._map(run_id, part, snapshots):
                        tutor_response_received = True
            if governed:
                final = await self.agent.aget_state(self.config)
                if final.interrupts:
                    self.run_state = "waiting_approval"
                    await self.emit("approval_requested", {"run_id": run_id, "interrupts": [
                        {"id": item.id, "kind": item.value.get("kind", "tool_approval")} for item in final.interrupts]})
                    return
                if fresh_draft:
                    event = tutor_message_event(final.values, self.definition.tutoring)
                    if event:
                        await self.emit("message", {"run_id": run_id, **event})
                        tutor_response_received = True
            if self.definition.tutoring is not None and not tutor_response_received:
                raise RuntimeError("No validated tutor response was produced.")
            exact = [s for s in snapshots if s["exact"]]
            await self.emit(
                "run_completed",
                {
                    "run_id": run_id,
                    "model_calls": len(snapshots),
                    "input_tokens": sum(s["used"] for s in exact) if exact else None,
                    "output_tokens": sum(s["output_tokens"] or 0 for s in exact) if exact else None,
                },
            )
        except asyncio.CancelledError:
            await self._repair_thread()
            await self.emit("run_cancelled", {"run_id": run_id})
        except Exception as error:
            traceback.print_exc(file=sys.stderr)
            await self.emit("run_failed", {"run_id": run_id, "error": f"{type(error).__name__}: {error}"})
        finally:
            if self.run_state != "waiting_approval":
                self.run_state = "idle"
            await self.emit("session_status", {"run_state": self.run_state})

    async def resume_approval(self, interrupt_id: str, decision: dict) -> None:
        """Trusted educator/backend entry point; never expose to an unauthenticated student socket."""
        if self.run_state != "waiting_approval":
            raise ValueError("No approval is pending.")
        self.run_state = "resuming"  # claim before the first await: one decision at a time
        try:
            snapshot = await self.agent.aget_state(self.config)
            pending = {item.id: item for item in snapshot.interrupts}
            if interrupt_id not in pending:
                raise ValueError("Approval does not belong to this session or is already resolved.")
        except Exception:
            self.run_state = "waiting_approval"
            raise
        self.run_state = "running"
        await self._run(str(uuid.uuid4()), Command(resume={interrupt_id: decision}))

    async def _map(self, run_id: str, part: dict[str, Any], snapshots: list[dict[str, Any]]) -> bool | None:
        if self.definition.tutoring is not None:
            handled = await publish_tutor_output(self, run_id, part)
            if handled is not None:
                return handled

        if part["type"] == "messages":
            chunk, _ = part["data"]
            if chunk.type in ("ai", "AIMessageChunk") and chunk.text:
                await self.emit("message_delta", {"run_id": run_id, "text": chunk.text}, persist=False)
        elif part["type"] == "custom":
            if part["data"].get("type") == "context_snapshot":
                snapshot = {k: v for k, v in part["data"].items() if k != "type"}
                snapshots.append(snapshot)
                await self.emit("context_snapshot", {"run_id": run_id, **snapshot})
        elif part["type"] == "updates":
            for update in part["data"].values():
                for message in (update or {}).get("messages", []):
                    if isinstance(message, AIMessage):
                        await self.emit("message", {"run_id": run_id, "id": message.id, "text": message.text})
                        for call in message.tool_calls:
                            await self.emit(
                                "tool_call", {"run_id": run_id, "id": call["id"], "name": call["name"], "args": call["args"]}
                            )
                    elif isinstance(message, ToolMessage):
                        await self.emit(
                            "tool_result",
                            {
                                "run_id": run_id,
                                "tool_call_id": message.tool_call_id,
                                "name": message.name,
                                "content": message.content,
                            },
                        )

    async def _repair_thread(self) -> None:
        """Give unanswered tool calls a result; OpenAI-compatible models reject a call without one."""
        messages = (await self.agent.aget_state(self.config)).values.get("messages", [])
        if not messages or not isinstance(messages[-1], AIMessage):
            return
        missing = [
            ToolMessage(content="Cancelled by user.", tool_call_id=c["id"], name=c["name"])
            for c in messages[-1].tool_calls
        ]
        if missing:
            # as_node="tools": the tools node writes ToolMessages to `messages` in the agent graph
            await self.agent.aupdate_state(self.config, {"messages": missing}, as_node="tools")

    async def cancel(self) -> None:
        task = self.run_task
        if task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def shutdown(self) -> None:
        await self.cancel()
        for socket in list(self.sockets):
            try:
                await socket.close()
            except Exception:
                pass
        self.sockets.clear()
        await self.events.close()
        if getattr(self, "learner_memory", None) is not None:
            self.learner_memory.close()
