import asyncio
import sys
import traceback
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket
from langchain_core.messages import AIMessage, ToolMessage

from ..builder import build_agent, run_input
from ..context import RunContext
from ..definitions import Definition, definition_hash
from ..events import EventStore
from ..persistence import create_resources
from ..settings import Settings
from ..tracing import run_config, user_context
from .requests import Answer, open_requests, resume_command

TRANSIENT = {"message_delta", "step_started", "pong", "ready", "error"}
RUN_EVENTS = ["run_started", "input_requested", "input_received", "run_completed", "run_cancelled", "run_failed"]
RUN_STATE_ERRORS = {"running": "run_in_progress", "waiting_input": "waiting_input"}


def _iso(ts: datetime) -> str:
    return ts.isoformat()


class SessionRuntime:
    """Serves exactly one session: agent, event log, connected sockets, one active run."""

    def __init__(
        self,
        settings: Settings,
        definition: Definition,
        owner_id: str | None = None,
        callbacks: list[Any] | None = None,
        test: bool = False,
    ) -> None:
        if not settings.session_id:
            raise ValueError("SESSION_ID is required to run the session server")
        self.session_id = settings.session_id
        self.definition = definition
        self.owner_id = owner_id
        self.callbacks = callbacks or []
        self.definition_hash = definition_hash(definition)
        self.events = EventStore(settings)
        self.agent = build_agent(definition, create_resources(settings, definition, owner_id, test))
        self.config = {"configurable": {"thread_id": self.session_id}}
        self.test = test  # started from the editor: results of internal nodes are shown
        nodes = definition.flow.nodes if definition.kind == "flow" else []
        self.internal_nodes = {n.id for n in nodes if n.type == "agent" and n.writes}
        # LangGraph counts every graph step. In an agent loop the call limits end the run first.
        self.state_fields = {f.name for f in definition.flow.state} if nodes else set()
        self.recursion_limit = definition.limits.max_steps if nodes else 1000
        self.seq = 0
        self.sockets: set[WebSocket] = set()
        self.run_task: asyncio.Task | None = None
        self.run_state = "idle"  # idle, running, waiting_input
        self.run_id: str | None = None
        self.requests: list[dict[str, Any]] = []  # open questions and approvals while waiting_input
        self.steps: dict[str, datetime] = {}
        self.emitted: set[str] = set()  # ids of messages and tool calls of the current run
        self.last_activity_at = datetime.now(timezone.utc)
        # Serializes seq assignment, persistence and broadcast with socket attach + replay.
        self.lock = asyncio.Lock()

    async def init(self) -> None:
        await self.events.ensure_indexes()
        self.seq = await self.events.last_seq(self.session_id)
        last = await self.events.last_of(self.session_id, RUN_EVENTS)
        if not last:
            return
        self.run_id = last["data"]["run_id"]
        if last["type"] == "input_requested":
            self.run_state, self.requests = "waiting_input", last["data"]["requests"]
            self.emitted = await self.events.item_ids(self.session_id, self.run_id)
        elif last["type"] in ("run_started", "input_received"):
            await self._repair_thread()
            await self.emit("run_failed", {"run_id": self.run_id, "error": "The session ended during the run."})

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

    def _config(self) -> dict[str, Any]:
        config = {**self.config, "recursion_limit": self.recursion_limit}
        return run_config(config, self.callbacks, self.session_id, self.owner_id)

    async def start_run(self, text: str, context: RunContext, socket: WebSocket) -> None:
        # Checked and set before the first await, so two messages cannot both start a run.
        if self.run_state != "idle":
            await self.send_to(socket, "error", {"code": RUN_STATE_ERRORS[self.run_state]})
            return
        self.run_state = "running"
        run_id = self.run_id = str(uuid.uuid4())
        self.emitted.clear()
        await self.emit("user_message", {"run_id": run_id, "text": text})
        await self.emit("run_started", {"run_id": run_id})
        await self.emit("session_status", {"run_state": "running"})
        self.run_task = asyncio.create_task(self._run(run_id, run_input(self.definition, text), context))

    async def resume(self, answers: list[Answer], context: RunContext, socket: WebSocket) -> None:
        """Answer all open requests, in their order, and continue the waiting run."""
        if self.run_state != "waiting_input":
            await self.send_to(socket, "error", {"code": "nothing_to_answer"})
            return
        try:
            command = resume_command(self.requests, answers)
        except ValueError:
            await self.send_to(socket, "error", {"code": "invalid_message"})
            return
        self.run_state = "running"
        self.requests = []
        run_id = self.run_id
        await self.emit("input_received", {"run_id": run_id, "answers": [a.model_dump() for a in answers]})
        await self.emit("session_status", {"run_state": "running"})
        self.run_task = asyncio.create_task(self._run(run_id, command, context))

    async def _run(self, run_id: str, graph_input: Any, context: RunContext) -> None:
        final_state = "idle"
        try:
            with user_context(self.owner_id):
                async for part in self.agent.astream(
                    graph_input,
                    self._config(),
                    context=context,
                    stream_mode=["messages", "custom", "updates", "tasks"],
                    subgraphs=True,
                    version="v2",
                ):
                    await self._map(run_id, part)
            requests = open_requests((await self.agent.aget_state(self.config)).interrupts)
            if requests:
                final_state, self.requests = "waiting_input", requests
                await self.emit("input_requested", {"run_id": run_id, "requests": requests})
            else:
                await self.emit("run_completed", {"run_id": run_id, **await self.events.run_usage(self.session_id, run_id)})
        except asyncio.CancelledError:
            await self._repair_thread()
            await self.emit("run_cancelled", {"run_id": run_id})
        except Exception as error:
            traceback.print_exc(file=sys.stderr)
            await self._repair_thread()
            await self.emit("run_failed", {"run_id": run_id, "error": f"{type(error).__name__}: {error}"})
        finally:
            self.run_state = final_state
            self.steps.clear()
            await self.emit("session_status", {"run_state": final_state})

    def _origin(self, ns: tuple[str, ...]) -> tuple[str | None, bool]:
        """Flow node that a stream part belongs to, and whether a subagent below the visible loop produced it."""
        if self.definition.kind != "flow":
            return None, bool(ns)
        return (ns[0].split(":")[0] if ns else None), len(ns) > 1

    async def _map(self, run_id: str, part: dict[str, Any]) -> None:
        kind, data = part["type"], part["data"]
        if kind == "custom":
            if data.get("type") == "context_snapshot":
                await self.emit("context_snapshot", {"run_id": run_id, **{k: v for k, v in data.items() if k != "type"}})
            elif data.get("type") == "evaluation" and self.test:
                await self.emit("evaluation", {"run_id": run_id, "result": data["result"], "explanation": data["explanation"]})
            return
        if kind == "tasks":
            if not part["ns"]:
                await self._step(run_id, data)
            return
        node, nested = self._origin(part["ns"])
        internal = node in self.internal_nodes
        if nested or (internal and not self.test):
            return
        origin = {"run_id": run_id, "node": node, **({"internal": True} if internal else {})}
        if kind == "messages":
            chunk, metadata = data
            answer = metadata.get("langgraph_node") == "model" and metadata.get("lc_source") != "summarization"
            if answer and chunk.type in ("ai", "AIMessageChunk") and chunk.text and not internal:
                await self.emit("message_delta", {**origin, "text": chunk.text}, persist=False)
        elif kind == "updates":
            # A flow repeats the messages of its agent nodes at the top level. Questions of input nodes are requests.
            if self.definition.kind == "flow" and not part["ns"]:
                return
            for update in data.values():
                messages = update.get("messages", []) if isinstance(update, dict) else []
                if isinstance(update, dict) and update.get("structured_response") is not None:
                    await self.emit("structured_output", {**origin, "value": update["structured_response"]})
                for message in messages if isinstance(messages, list) else []:
                    await self._emit_message(origin, message)

    async def _emit_message(self, origin: dict[str, Any], message: Any) -> None:
        if isinstance(message, AIMessage):
            # The approval middleware writes the message with its tool calls again when a run continues.
            if message.text.strip() and self._is_new(message.id):
                await self.emit("message", {**origin, "id": message.id, "text": message.text})
            for call in message.tool_calls:
                if self._is_new(call["id"]):
                    await self.emit("tool_call", {**origin, "id": call["id"], "name": call["name"], "args": call["args"]})
        elif isinstance(message, ToolMessage):
            await self.emit(
                "tool_result",
                {**origin, "tool_call_id": message.tool_call_id, "name": message.name, "content": message.text},
            )

    def _is_new(self, item_id: str) -> bool:
        if item_id in self.emitted:
            return False
        self.emitted.add(item_id)
        return True

    async def _step(self, run_id: str, task: dict[str, Any]) -> None:
        """Start and end of a top-level graph node, without middleware hooks (name with a dot), error handlers and waiting nodes."""
        if "." in task["name"] or task["name"].startswith("__") or task.get("interrupts"):
            return
        step = {"run_id": run_id, "task_id": task["id"], "node": task["name"]}
        if "triggers" in task:
            self.steps[task["id"]] = datetime.now(timezone.utc)
            await self.emit("step_started", step, persist=False)
            return
        started = self.steps.pop(task["id"], None) or datetime.now(timezone.utc)
        duration = (datetime.now(timezone.utc) - started).total_seconds()
        error = str(task["error"]) if task.get("error") else None
        # Values of the state are internal results: only the editor sees them.
        written = {k: v for k, v in (task.get("result") or {}).items() if k in self.state_fields} if self.test else {}
        timing = {"started_at": _iso(started), "duration_ms": round(duration * 1000)}
        await self.emit("step", {**step, **timing, "error": error, **({"state": written} if written else {})})

    async def _repair_thread(self) -> None:
        """Give unanswered tool calls a result; OpenAI-compatible models reject a call without one.

        A flow stores only finished node results, so there is nothing to repair.
        """
        if self.definition.kind == "flow":
            return
        messages = (await self.agent.aget_state(self.config)).values.get("messages", [])
        answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
        last = next((m for m in reversed(messages) if isinstance(m, AIMessage)), None)
        missing = [
            ToolMessage(content="Cancelled.", tool_call_id=c["id"], name=c["name"])
            for c in (last.tool_calls if last else [])
            if c["id"] not in answered
        ]
        if missing:
            # as_node="tools": the tools node writes ToolMessages to `messages` in the agent graph
            await self.agent.aupdate_state(self.config, {"messages": missing}, as_node="tools")

    async def cancel(self) -> None:
        if self.run_state == "waiting_input":
            self.run_state, self.requests = "idle", []
            await self._repair_thread()
            await self.emit("run_cancelled", {"run_id": self.run_id})
            await self.emit("session_status", {"run_state": "idle"})
            return
        await self._cancel_task()

    async def _cancel_task(self) -> None:
        task = self.run_task
        if task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def shutdown(self) -> None:
        await self._cancel_task()  # a waiting run stays open and continues after the next start
        for socket in list(self.sockets):
            try:
                await socket.close()
            except Exception:
                pass
        self.sockets.clear()
        await self.events.close()
