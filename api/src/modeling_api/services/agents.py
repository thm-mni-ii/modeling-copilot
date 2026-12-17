"""Small, server-only adapter for the agent orchestrator HTTP API.

The API manages no session state: it checks the user and the ownership of a
session and forwards the call.  The orchestrator owns the lifecycle, and its
service key never reaches a browser.
"""

from typing import Any
from urllib.parse import quote

import httpx

from modeling_api.core.auth import User
from modeling_api.core.config import settings
from modeling_api.core.errors import ApiError, not_found

# Orchestrator internals that are not part of the public session shape.
_INTERNAL_FIELDS = ("pod_name", "runtime_image")


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.agents_service_key}"}


def _error_message(response: httpx.Response) -> str:
    try:
        return str(response.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return "The agent service rejected the request."


async def _request(method: str, path: str, **kwargs: Any) -> Any:
    try:
        async with httpx.AsyncClient(
            base_url=settings.agents_base_url.rstrip("/"),
            timeout=settings.agents_request_timeout_seconds,
        ) as client:
            response = await client.request(method, path, headers=_headers(), **kwargs)
    except httpx.HTTPError as error:
        raise ApiError(503, "AGENTS_UNAVAILABLE", "The agent service is currently unavailable.") from error
    if response.status_code in (401, 403):
        raise ApiError(503, "AGENTS_UNAUTHORIZED", "The agent service rejected its credentials.")
    if response.status_code == 404:
        raise not_found()
    if response.status_code == 409:
        raise ApiError(409, "INVALID_STATE", _error_message(response))
    if response.status_code == 422:
        raise ApiError(422, "INVALID_REQUEST", _error_message(response))
    if response.status_code >= 400:
        raise ApiError(503, "AGENTS_REQUEST_FAILED", "The agent service could not process the request.")
    try:
        return response.json()
    except ValueError as error:
        raise ApiError(503, "AGENTS_REQUEST_FAILED", "The agent service did not return valid JSON.") from error


def _public(session: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in session.items() if key not in _INTERNAL_FIELDS}


async def create_session(user: User, definition_id: str, model_id: str | None) -> dict[str, Any]:
    body: dict[str, Any] = {"owner_id": user.id, "definition_id": definition_id}
    if model_id is not None:
        body["model_id"] = model_id
    return _public(await _request("POST", "/sessions", json=body))


async def list_sessions(user: User, include_archived: bool) -> list[dict[str, Any]]:
    params = {"owner_id": user.id, "include_archived": str(include_archived).lower()}
    return [_public(session) for session in await _request("GET", "/sessions", params=params)]


async def _owned(session_id: str, user: User) -> dict[str, Any]:
    session = await _request("GET", f"/sessions/{quote(session_id, safe='')}")
    # A foreign session looks exactly like a missing one.
    if session.get("owner_id") != user.id:
        raise not_found()
    return session


async def owned_session(session_id: str, user: User) -> dict[str, Any]:
    return _public(await _owned(session_id, user))


async def session_action(session_id: str, user: User, action: str) -> dict[str, Any]:
    await _owned(session_id, user)
    return _public(await _request("POST", f"/sessions/{quote(session_id, safe='')}/{action}"))


async def session_events(session_id: str, user: User, after_seq: int) -> Any:
    await _owned(session_id, user)
    return await _request("GET", f"/sessions/{quote(session_id, safe='')}/events", params={"after_seq": after_seq})
