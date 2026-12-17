import asyncio
import logging
import secrets
from contextlib import asynccontextmanager
from typing import Any

import websockets
from fastapi import Depends, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..settings import Settings
from .pods import PodDriver
from .service import SessionError, SessionService
from .sessions import SessionStore, to_api

logging.basicConfig(level=logging.INFO)
settings = Settings.from_env()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not settings.agents_service_key:
        raise RuntimeError("AGENTS_SERVICE_KEY must be set; the orchestrator refuses to start without it")
    store = SessionStore(settings)
    await store.ensure_indexes()
    app.state.store = store
    app.state.service = service = SessionService(settings, store, PodDriver(settings))
    await service.maintenance()
    loop = asyncio.create_task(service.run_maintenance_loop())
    yield
    loop.cancel()
    await asyncio.gather(loop, return_exceptions=True)
    await store.close()


app = FastAPI(title="agent-orchestrator", lifespan=lifespan)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


@app.exception_handler(SessionError)
async def session_error_handler(request: Request, error: SessionError) -> JSONResponse:
    return _error(error.status, error.code, error.message)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, error: RequestValidationError) -> JSONResponse:
    return _error(422, "invalid_request", str(error.errors()))


def _bearer_ok(header: str | None) -> bool:
    token = header[7:] if header and header.startswith("Bearer ") else ""
    return secrets.compare_digest(token.encode(), settings.agents_service_key.encode())


def require_auth(request: Request) -> None:
    if not _bearer_ok(request.headers.get("authorization")):
        raise SessionError(401, "unauthorized", "Missing or invalid bearer token")


def service_of(connection: Request | WebSocket) -> SessionService:
    return connection.app.state.service


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok", "image": settings.agents_image}


class CreateSession(BaseModel):
    owner_id: str
    definition_id: str
    model_id: str | None = None


@app.post("/sessions", status_code=201, dependencies=[Depends(require_auth)])
async def create_session(body: CreateSession, request: Request) -> dict:
    return to_api(await service_of(request).create(body.owner_id, body.definition_id, body.model_id))


@app.get("/sessions", dependencies=[Depends(require_auth)])
async def list_sessions(owner_id: str, request: Request, include_archived: bool = False) -> list[dict]:
    return [to_api(d) for d in await request.app.state.store.list(owner_id, include_archived)]


# Declared before `/sessions/{id}` routes so `drain` is not read as an id.
@app.post("/sessions/drain", dependencies=[Depends(require_auth)])
async def drain(request: Request) -> dict:
    return {"stopped": await service_of(request).drain()}


@app.get("/sessions/{session_id}", dependencies=[Depends(require_auth)])
async def get_session(session_id: str, request: Request) -> dict:
    doc = await request.app.state.store.get(session_id)
    if not doc:
        raise SessionError(404, "not_found", f"Session '{session_id}' not found")
    return to_api(doc)


def _action(name: str) -> None:
    async def handler(session_id: str, request: Request) -> dict:
        return to_api(await getattr(service_of(request), name)(session_id))

    app.post(f"/sessions/{{session_id}}/{name}", dependencies=[Depends(require_auth)])(handler)


for _name in ("start", "stop", "archive", "unarchive"):
    _action(_name)


@app.get("/sessions/{session_id}/events", dependencies=[Depends(require_auth)])
async def session_events(session_id: str, request: Request, after_seq: int = 0) -> list[dict[str, Any]]:
    store: SessionStore = request.app.state.store
    if not await store.get(session_id):
        raise SessionError(404, "not_found", f"Session '{session_id}' not found")
    cursor = store.events.find({"session_id": session_id, "seq": {"$gt": after_seq}}, {"_id": 0}).sort("seq", 1)
    return [
        {"v": 1, "type": e["type"], "seq": e["seq"], "ts": e["ts"].isoformat(), "data": e["data"]}
        for e in await cursor.to_list()
    ]


async def _pump_to_pod(client: WebSocket, pod) -> None:
    while True:
        await pod.send(await client.receive_text())


async def _pump_to_client(client: WebSocket, pod) -> None:
    async for frame in pod:
        if isinstance(frame, str):
            await client.send_text(frame)


@app.websocket("/sessions/{session_id}/ws")
async def session_ws(client: WebSocket, session_id: str, after_seq: int = 0) -> None:
    # Accepted first so the client sees a close code instead of an HTTP 403.
    await client.accept()
    if not _bearer_ok(client.headers.get("authorization")):
        await client.close(4401)
        return
    service = service_of(client)
    doc = await service.store.get(session_id)
    if not doc:
        await client.close(4404)
        return
    pod = await service.pods.get(doc["pod_name"]) if doc["status"] == "active" and doc["pod_name"] else None
    if not pod or not pod["ready"] or not pod["ip"]:
        await client.close(4409)
        return
    try:
        async with websockets.connect(f"ws://{pod['ip']}:8080/ws?after_seq={after_seq}", max_size=None) as upstream:
            tasks = [asyncio.create_task(_pump_to_pod(client, upstream)), asyncio.create_task(_pump_to_client(client, upstream))]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    except (OSError, websockets.WebSocketException):
        pass
    try:
        await client.close()
    except (RuntimeError, WebSocketDisconnect):
        pass
