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
# The rest of a definition (instructions, internal steps) is not for the people who use the agent.
_PUBLIC_DEFINITION_FIELDS = ("id", "version", "title", "kind", "model")


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.agents_service_key}"}


def _rejected(response: httpx.Response) -> ApiError:
    try:
        error = response.json()["error"]
        return ApiError(response.status_code, str(error["code"]).upper(), str(error["message"]))
    except (ValueError, KeyError, TypeError):
        return ApiError(response.status_code, "AGENTS_REJECTED", "The agent service rejected the request.")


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
    if response.status_code in (409, 422):
        raise _rejected(response)
    if response.status_code >= 400:
        raise ApiError(503, "AGENTS_REQUEST_FAILED", "The agent service could not process the request.")
    try:
        return response.json()
    except ValueError as error:
        raise ApiError(503, "AGENTS_REQUEST_FAILED", "The agent service did not return valid JSON.") from error


def _public(session: dict[str, Any]) -> dict[str, Any]:
    public = {key: value for key, value in session.items() if key not in _INTERNAL_FIELDS}
    public["definition"] = {key: session["definition"].get(key) for key in _PUBLIC_DEFINITION_FIELDS}
    return public


async def create_session(user: User, definition_id: str, test: bool) -> dict[str, Any]:
    if test:
        require_admin(user)
    body = {"owner_id": user.id, "definition_id": definition_id, "test": test}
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


def require_admin(user: User) -> None:
    if not user.is_admin:
        raise ApiError(403, "FORBIDDEN", "The administration of agents requires administrator access.")


async def list_published_definitions() -> list[dict[str, Any]]:
    return await _request("GET", "/definitions/published")


async def manage(user: User, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    """Forward a call of the administration; the orchestrator validates the content itself."""
    require_admin(user)
    return await _request(method, path, **({"json": body} if body is not None else {}))


async def manage_definitions(user: User, method: str, path: str = "", body: dict[str, Any] | None = None) -> Any:
    return await manage(user, method, f"/definitions{path}", body)
