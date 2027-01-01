from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from pymongo import AsyncMongoClient

from ..definitions import Definition, load_definition
from ..settings import Settings
from ..tracing import setup_tracing
from .requests import CLIENT_MESSAGE
from .session import SessionRuntime


@asynccontextmanager
async def lifespan(app: FastAPI):
    callbacks = setup_tracing()
    settings = Settings.from_env()
    client = AsyncMongoClient(settings.mongodb_uri, tz_aware=True)
    doc = await client[settings.agents_database]["agent_sessions"].find_one({"_id": settings.session_id})
    await client.close()
    owner_id = doc["owner_id"] if doc else None
    if doc:
        definition = Definition(**doc["definition"])
    else:  # local dev without orchestrator
        definition = load_definition(settings.definition_id)
        if settings.model_id:
            definition = definition.model_copy(update={"model": settings.model_id})
    app.state.runtime = runtime = SessionRuntime(
        settings, definition, owner_id, callbacks, test=bool(doc and doc.get("test"))
    )
    await runtime.init()
    yield
    await runtime.shutdown()


app = FastAPI(lifespan=lifespan)


@app.get("/healthz")
async def healthz() -> dict:
    runtime: SessionRuntime = app.state.runtime
    return {
        "status": "ok",
        "definition": f"{runtime.definition.id}@{runtime.definition.version}",
        "definition_hash": runtime.definition_hash,
        **runtime.status(),
    }


# shortcut: no auth inside the pod, only reachable from the orchestrator; NetworkPolicy in S3
@app.websocket("/ws")
async def websocket_endpoint(socket: WebSocket, after_seq: int = 0) -> None:
    runtime: SessionRuntime = app.state.runtime
    await socket.accept()
    ready = {
        "session_id": runtime.session_id,
        "run_state": runtime.run_state,
        "definition": f"{runtime.definition.id}@{runtime.definition.version}",
        "definition_hash": runtime.definition_hash,
    }
    await runtime.attach(socket, after_seq, ready)
    try:
        while True:
            try:
                message = CLIENT_MESSAGE.validate_json(await socket.receive_text())
            except ValidationError:
                await runtime.send_to(socket, "error", {"code": "invalid_message"})
                continue
            if message.type == "message":
                await runtime.start_run(message.data.text, message.data.context, socket)
            elif message.type == "resume":
                await runtime.resume(message.data.answers, message.data.context, socket)
            elif message.type == "cancel":
                await runtime.cancel()
            else:
                await runtime.send_to(socket, "pong", {})
    except WebSocketDisconnect:
        pass
    finally:
        runtime.sockets.discard(socket)
