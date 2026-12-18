"""REST calls to Collab-Kit (CK) with the service token.

Only the calls that sharing needs; what happens while sharing is in share.py.
The client returns answers unchanged as JSON.
"""

from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx

from modeling_api.core.config import settings
from modeling_api.core.errors import not_found
from modeling_api.services.collab_kit.errors import ck_refused, ck_request_failed, ck_unavailable
from modeling_api.services.collab_kit.token import service_token

# For tests only: another transport instead of the network.
_transport: httpx.AsyncBaseTransport | None = None


async def _request(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    try:
        async with httpx.AsyncClient(
            base_url=settings.ck_base_url, timeout=15, transport=_transport
        ) as client:
            response = await client.request(
                method, path, json=body, headers={"Authorization": f"Bearer {service_token()}"}
            )
    except httpx.HTTPError as error:
        raise ck_unavailable() from error
    # An unknown object (room, group) is just as unknown to the caller.
    if response.status_code == 404:
        raise not_found()
    if not response.is_success:
        # On errors CK answers with {"error": "..."}, for some refusals also with a code.
        try:
            answer = response.json()
        except ValueError:
            answer = {}
        if not isinstance(answer, dict):
            answer = {}
        refused = ck_refused(answer.get("code", ""))
        if refused:
            raise refused
        raise ck_request_failed(response.status_code, answer.get("error", ""))
    return response.json()


async def create_room(name: str, settings: dict[str, Any] | None = None) -> dict:
    return await _request("POST", "/rooms", {"name": name, "settings": settings or {}})


async def get_room(room_id: str) -> dict:
    return await _request("GET", f"/rooms/{room_id}")


async def list_rooms() -> list[dict]:
    """All rooms the service sees; with its rights everywhere, that is all of them."""
    return await _request("GET", "/me/rooms")


async def room_presence(room_id: str) -> list[dict]:
    """Who is connected to which workpiece of the room right now: `workpieceId`, `actorId`, `connections`."""
    return await _request("GET", f"/rooms/{room_id}/presence")


async def update_room_settings(room_id: str, settings: dict[str, Any]) -> dict:
    """CK replaces the settings as a whole; the caller must send foreign keys along."""
    return await _request("PATCH", f"/rooms/{room_id}", {"settings": settings})


async def rename_room(room_id: str, name: str) -> dict:
    return await _request("PATCH", f"/rooms/{room_id}", {"name": name})


async def create_group(
    name: str, members: list[str] | None = None, settings: dict[str, Any] | None = None
) -> dict:
    return await _request(
        "POST", "/groups", {"name": name, "members": members or [], "settings": settings or {}}
    )


async def list_groups() -> list[dict]:
    return await _request("GET", "/groups")


async def get_group(group_id: str) -> dict:
    return await _request("GET", f"/groups/{group_id}")


async def update_group_settings(group_id: str, settings: dict[str, Any]) -> dict:
    """CK replaces the settings as a whole; the caller must send foreign keys along."""
    return await _request("PATCH", f"/groups/{group_id}", {"settings": settings})


async def rename_group(group_id: str, name: str) -> dict:
    return await _request("PATCH", f"/groups/{group_id}", {"name": name})


async def add_member(group_id: str, actor_id: str) -> dict:
    return await _request("POST", f"/groups/{group_id}/members", {"actorId": actor_id})


async def remove_member(group_id: str, actor_id: str) -> dict:
    # The ID comes from tokens; encoded so that no character changes the path.
    return await _request("DELETE", f"/groups/{group_id}/members/{quote(actor_id, safe='')}")


async def set_grant(
    group_id: str, rights: list[str], room_id: str | None = None, anonymous: bool = False
) -> dict:
    """Sets what the group may do in the room and replaces the previous grant there."""
    body: dict[str, Any] = {"groupId": group_id, "rights": rights, "anonymous": anonymous}
    if room_id is not None:
        body["scope"] = {"kind": "room", "id": room_id}
    return await _request("PUT", "/grants", body)


async def list_grants(room_id: str) -> list[dict]:
    """The grants that sit on exactly this room."""
    return await _request("GET", f"/grants?scopeKind=room&scopeId={room_id}")


async def list_workpieces() -> list[dict]:
    """All workpieces the service sees, with their contract."""
    return await _request("GET", "/workpieces")


async def create_workpiece(workpiece: dict[str, Any]) -> dict:
    """Creates a workpiece; `roomId` in the body puts it into the room right away."""
    return await _request("POST", "/workpieces", workpiece)


async def create_task(task: dict[str, Any]) -> dict:
    """Creates a task; `detail` stays fixed afterwards, CK only changes the state."""
    return await _request("POST", "/tasks", task)


async def add_workpiece_to_room(room_id: str, workpiece_id: str) -> dict:
    return await _request("POST", f"/rooms/{room_id}/workpieces", {"workpieceId": workpiece_id})


async def remove_workpiece_from_room(room_id: str, workpiece_id: str) -> dict:
    return await _request("DELETE", f"/rooms/{room_id}/workpieces/{workpiece_id}")


async def workpiece_activity(workpiece_id: str) -> list[dict]:
    """The latest trace per person on the workpiece (`actorId`, `at`, `kind`), newest first; empty without traces."""
    return await _request("GET", f"/workpieces/{workpiece_id}/activity")


async def changed_since(workpiece_id: str, since: datetime) -> bool:
    """Whether the workpiece was written after `since`; the activity of CK does not count live changes."""
    # An ObjectId starts with the time, so one made of it cuts the list of changes there.
    cursor = f"{int(since.timestamp()):08x}{'0' * 16}"
    return bool(await _request("GET", f"/workpieces/{workpiece_id}/updates?since={cursor}&limit=1"))


async def archive_workpiece(workpiece_id: str, reason: str) -> dict:
    """Moves the workpiece with its branches into the CK archive; open connections end with 4403."""
    return await _request("POST", f"/workpieces/{workpiece_id}/archive", {"reason": reason})


async def archive_room(room_id: str, reason: str) -> dict:
    """Moves the room into the CK archive; its workpieces stay live."""
    return await _request("POST", f"/rooms/{room_id}/archive", {"reason": reason})


async def archive_group(group_id: str, reason: str) -> dict:
    """Moves the group with its members into the CK archive; its grants have no effect meanwhile."""
    return await _request("POST", f"/groups/{group_id}/archive", {"reason": reason})


async def list_archive() -> list[dict]:
    """What is in the CK archive, newest first: `_id`, `kind` (room, group, workpiece), `name`, `reason`."""
    return await _request("GET", "/archive")


async def restore_archived(entry_id: str) -> dict:
    """Brings an archive entry back under its keys; a workpiece goes back into the rooms it was last in."""
    return await _request("POST", f"/archive/{entry_id}/restore")


async def get_settings(key: str) -> dict[str, Any]:
    """The values of one area of the collab settings; CK returns an area never set as {}."""
    return await _request("GET", f"/settings/{key}")
