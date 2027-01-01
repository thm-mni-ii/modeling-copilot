"""Authenticated endpoints that check ownership of agent sessions and forward to the orchestrator."""

import asyncio
import logging
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, WebSocketException

from modeling_api.core.auth import user_from_token
from modeling_api.core.config import settings
from modeling_api.core.errors import ApiError
from modeling_api.routes.deps import CurrentUser
from modeling_api.services import agents

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent-sessions", tags=["Agent sessions"])
ws_router = APIRouter(prefix="/v1/agent-sessions", tags=["Agent sessions"])

AUTH_TIMEOUT_SECONDS = 5


class AgentSessionCreate(BaseModel):
    definition_id: str
    test: bool = False  # administrators only: run the saved draft


@router.post("", status_code=201)
async def create_agent_session(body: AgentSessionCreate, user: CurrentUser):
    return await agents.create_session(user, body.definition_id, body.test)


@router.get("")
async def list_agent_sessions(user: CurrentUser, include_archived: bool = False):
    return await agents.list_sessions(user, include_archived)


@router.get("/{session_id}")
async def get_agent_session(session_id: str, user: CurrentUser):
    return await agents.owned_session(session_id, user)


@router.get("/{session_id}/events")
async def agent_session_events(session_id: str, user: CurrentUser, after_seq: int = Query(0, ge=0)):
    return await agents.session_events(session_id, user, after_seq)


@router.post("/{session_id}/{action}")
async def agent_session_action(
    session_id: str, action: Literal["start", "stop", "archive", "unarchive"], user: CurrentUser
):
    return await agents.session_action(session_id, user, action)


async def _first_frame_user(websocket: WebSocket):
    """Return the user from the first `auth` frame, or None if it is missing, late or invalid."""
    try:
        frame = await asyncio.wait_for(websocket.receive_json(), AUTH_TIMEOUT_SECONDS)
        if frame.get("type") != "auth" or not isinstance(frame.get("token"), str):
            return None
        return user_from_token(frame["token"])
    except (asyncio.TimeoutError, ValueError, AttributeError, ApiError, WebSocketDisconnect):
        return None


def _close_code(code: int | None) -> int:
    # 1005/1006 and friends may not be sent in a close frame.
    return code if code is not None and (code == 1000 or 3000 <= code <= 4999) else 1011


async def _browser_to_upstream(websocket: WebSocket, upstream) -> None:
    try:
        while True:
            await upstream.send(await websocket.receive_text())
    except WebSocketDisconnect:
        pass


async def _upstream_to_browser(websocket: WebSocket, upstream) -> None:
    async for message in upstream:
        await websocket.send_text(message if isinstance(message, str) else message.decode())


@ws_router.websocket("/{session_id}/ws")
async def agent_session_ws(websocket: WebSocket, session_id: str, after_seq: int = Query(0, ge=0)):
    await websocket.accept()
    user = await _first_frame_user(websocket)
    if user is None:
        await websocket.close(4401)
        return
    try:
        await agents.owned_session(session_id, user)
    except ApiError as error:
        await websocket.close(4404 if error.status == 404 else 1011)
        return
    base = settings.agents_base_url.rstrip("/").replace("http", "ws", 1)
    url = f"{base}/sessions/{quote(session_id, safe='')}/ws?after_seq={after_seq}"
    code = 1011
    try:
        async with connect(url, additional_headers={"Authorization": f"Bearer {settings.agents_service_key}"}) as upstream:
            tasks = [
                asyncio.create_task(_browser_to_upstream(websocket, upstream)),
                asyncio.create_task(_upstream_to_browser(websocket, upstream)),
            ]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            if upstream.close_code is not None:
                code = _close_code(upstream.close_code)
            elif tasks[0].done():
                code = 1000  # the browser left
    except (WebSocketException, OSError) as error:
        logger.warning("Agent websocket failed: %s", type(error).__name__)
    try:
        await websocket.close(code)
    except (RuntimeError, WebSocketDisconnect):
        pass  # already closed by the browser
