"""Sharing a model in a Collab-Kit room.

Each host has exactly one room with the groups "hosts" and "visitors"; it is created on the
first share and reused afterwards. Sharing happens in a new workpiece inside it.
"""

import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from modeling_api.core.errors import ApiError, not_found
from modeling_api.services import models
from modeling_api.services.collab_kit import archive, client, store
from modeling_api.services.collab_kit.errors import link_closed, not_sharing, other_model_shared, share_not_saved
from modeling_api.services.collab_kit.workpieces import create_model_workpiece

# The host may do everything in the room.
HOST_RIGHTS = ["see", "speak", "edit", "plan", "decide", "manage"]

# This long before a share without changes ends, the host is asked.
WARN_SECONDS = 300

# The code of a share: four characters, without those that look alike (0/O, 1/I); 32**4 are about a million.
CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 4

# Whoever misses this often within the window must wait; four characters could otherwise be guessed.
CODE_MISSES = 10
CODE_WINDOW_SECONDS = 600
_misses: dict[str, list[float]] = {}

# What goes back to the visitors on reopening; the backend restores nothing more.
RESTORABLE = ["see", "speak", "edit"]


def visitor_rights(edit: bool, comment: bool) -> list[str]:
    """Visitors always see, otherwise the invitation would be pointless; `speak` is the right to comment."""
    return ["see", *(["speak"] if comment else []), *(["edit"] if edit else [])]


async def _create_room(host_id: str, name: str) -> dict[str, Any]:
    """Creates the room and both groups. The host group comes last, because the room is found through it."""
    room_id = (await client.create_room(name))["_id"]
    visitors = await client.create_group(
        f"Visitors {host_id}", [], store.group_settings(store.VISITORS, room_id)
    )
    hosts = await client.create_group(
        f"Host {host_id}", [host_id], store.group_settings(store.HOSTS, room_id, host_id)
    )
    await client.set_grant(hosts["_id"], HOST_RIGHTS, room_id)
    groups = {store.HOSTS: hosts["_id"], store.VISITORS: visitors["_id"]}
    await store.save(room_id, open=False, workpieceId=None, groups=groups)
    return {"roomId": room_id, "open": False, "workpieceId": None, "groups": groups}


async def _new_code() -> str:
    """A code that no running share has."""
    taken = {current["code"] for current in await store.open_rooms()}
    while True:
        code = "".join(secrets.choice(CODE_CHARS) for _ in range(CODE_LENGTH))
        if code not in taken:
            return code


async def room_of_code(user_id: str, code: str) -> str:
    """The room of a running share with this code, whatever the case; unknown codes are a 404 and count as a miss.

    Too many misses of one user in a short time are a 429 until the oldest has left the window.
    """
    now = time.monotonic()
    misses = [at for at in _misses.get(user_id, []) if now - at < CODE_WINDOW_SECONDS]
    if len(misses) >= CODE_MISSES:
        _misses[user_id] = misses
        raise ApiError(429, "CODE_TRIES", "Too many wrong codes. Try again in a few minutes.")
    wanted = code.strip().upper()
    for current in await store.open_rooms():
        if current["code"] == wanted:
            return current["roomId"]
    _misses[user_id] = [*misses, now]
    raise not_found()


async def join(user_id: str, room_id: str) -> tuple[str, str, str]:
    """Adds the user as a visitor and returns the workpiece, the role ("host" or "visitor") and the ID of the host.

    Whoever is already in is not added again and still gets through when the host has closed the
    link for new visitors. In a closed room there is nothing to open for anyone.
    """
    current = await store.read(room_id)
    if not current["open"] or not current["workpieceId"]:
        raise not_sharing(403)
    hosts = await client.get_group(current["groups"][store.HOSTS])
    visitors = await client.get_group(current["groups"][store.VISITORS])
    if user_id in hosts["members"]:
        return current["workpieceId"], "host", current["hostId"]
    if user_id in visitors["members"]:
        return current["workpieceId"], "visitor", current["hostId"]
    if not current["joinable"]:
        raise link_closed()
    await client.add_member(visitors["_id"], user_id)
    return current["workpieceId"], "visitor", current["hostId"]


async def leave(user_id: str, room_id: str) -> None:
    """Takes the user out of the visitors of the room; a visitor can always go, whatever the host does.

    A room that is closed, gone or never shared is nothing to leave, and whoever is no visitor
    (the host included) is not touched, so the call can be repeated.
    """
    try:
        current = await store.read(room_id)
    except ApiError as error:
        if error.status != 404:
            raise
        # Without a room the working copy is orphaned all the more.
        await models.delete_room_models(room_id, user_id)
        return
    visitors = await client.get_group(current["groups"][store.VISITORS])
    if user_id in visitors["members"]:
        await client.remove_member(visitors["_id"], user_id)
    # The working copy of the host goes only with `close`.
    if user_id != current["hostId"]:
        await models.delete_room_models(room_id, user_id)


async def share(
    host_id: str,
    name: str,
    contract: dict[str, Any],
    units: list[dict[str, Any]],
    anonymous: bool,
    edit: bool,
    comment: bool,
    task: dict[str, Any] | None = None,
    model_id: str | None = None,
) -> tuple[str, str, bool]:
    """Shares in a new workpiece; the room and groups of the host are reused.

    With `task` (title, text, version) the task comes along: its text as a fixed CK task, plus a
    second workpiece for marks and notes. The contract of the model points to both.

    Returns the room, the workpiece and whether it was newly created. If the host is already
    sharing, everything stays as it is, including the rights they have changed in the room since.
    """
    # A half-created room (aborted while creating) is already skipped in find_by_owner.
    current = await store.find_by_owner(host_id) or await _create_room(host_id, name)
    room_id = current["roomId"]

    if current["workpieceId"]:
        # Otherwise the state of one model would end up in another one.
        if current.get("modelId") and current["modelId"] != model_id:
            raise other_model_shared()
        if current.get("ended"):
            # The browser of the host still has to save the state into the model; discarding it here would lose it.
            if current.get("modelId"):
                raise share_not_saved()
            # Without a model nothing can be saved: the old workpieces leave the room as they are.
            await _remove_workpieces(current)
        elif current["open"]:
            return room_id, current["workpieceId"], False

    await client.set_grant(
        current["groups"][store.VISITORS], visitor_rights(edit, comment), room_id, anonymous
    )
    workpiece_id, task_workpiece_id = await create_model_workpiece(room_id, name, contract, units, task)
    # Safety net: copies of earlier shares of this room that were still open when it closed and were left behind.
    await models.delete_room_models(room_id, keep_workpiece_id=workpiece_id)
    # A new share starts clean: nothing remembered from a lock before may carry over.
    await store.save(
        room_id,
        open=True,
        joinable=True,
        workpieceId=workpiece_id,
        taskWorkpieceId=task_workpiece_id,
        before=None,
        autoLocked=False,
        activeAt=_now().isoformat(),
        ended=False,
        modelId=model_id,
        code=await _new_code(),
    )
    return room_id, workpiece_id, True


async def own_share(host_id: str) -> dict[str, Any]:
    """The share of the host as stored; a host who never shared gets a 404."""
    current = await store.find_by_owner(host_id)
    if current is None:
        raise not_found()
    return current


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def idle(current: dict[str, Any], seconds: int) -> bool:
    """Whether nothing happened for that long: the host did not share, open or keep the room, and nobody changed anything."""
    since = _now() - timedelta(seconds=seconds)
    active_at = current.get("activeAt")
    if active_at and datetime.fromisoformat(active_at) > since:
        return False
    for workpiece_id in filter(None, (current["workpieceId"], current["taskWorkpieceId"])):
        if await client.changed_since(workpiece_id, since):
            return False
    return True


async def _connected(room_id: str) -> set[str] | None:
    """Who is connected right now; None if CK does not answer."""
    try:
        return {entry["actorId"] for entry in await client.room_presence(room_id)}
    except ApiError:
        return None


async def _remove_visitors(current: dict[str, Any]) -> None:
    visitors = await client.get_group(current["groups"][store.VISITORS])
    for member in visitors["members"]:
        await client.remove_member(visitors["_id"], member)


async def _remove_workpieces(current: dict[str, Any]) -> None:
    room = await client.get_room(current["roomId"])
    for workpiece_id in (current["workpieceId"], current["taskWorkpieceId"]):
        if workpiece_id in room["workpieces"]:
            await client.remove_workpiece_from_room(current["roomId"], workpiece_id)


async def end(current: dict[str, Any]) -> None:
    """Ends a share without changes: nobody gets in anymore, the workpieces stay until the host has saved and closed."""
    room_id = current["roomId"]
    here = await _connected(room_id)
    # Lock first, `ended` last: if a step fails, the room is not ended yet and the sweep tries again.
    await store.save(room_id, open=False, autoLocked=False)
    await _remove_visitors(current)
    # The copies of visitors who are still connected go when they leave, as on `close`.
    if here is not None:
        await models.delete_room_models(room_id, except_owners=here | {current["hostId"]})
    await store.save(room_id, ended=True)


def _restored(before: dict[str, Any]) -> list[str]:
    """The remembered rights, cleaned up: `see` always, otherwise only what visitors may have."""
    rights = before.get("rights")
    return ["see", *[r for r in RESTORABLE[1:] if isinstance(rights, list) and r in rights]]


async def set_open(host_id: str, open_: bool, auto: bool = False) -> None:
    """Locks the room or opens it again (aborted while leaving).

    Locked, nobody gets in and the visitors can no longer edit, so that everyone sees the same
    state while the host saves. The room remembers their rights from before.

    Two ends are kept apart: what the host does is orderly and never counts as `auto`; only the sweep
    locks with `auto=True`, because the host is gone, and only such a lock does it open again.
    """
    current = await own_share(host_id)
    if open_ and current["ended"]:
        raise not_sharing()
    room_id, visitors = current["roomId"], current["groups"][store.VISITORS]
    if not open_:
        # Already locked: what was remembered stays, otherwise the already reduced rights would be in there.
        before = current["before"]
        if before is None:
            granted = next(
                (g for g in await client.list_grants(room_id) if g["groupId"] == visitors), {}
            )
            before = {"rights": granted.get("rights", ["see"]), "anonymous": granted.get("anonymous") is True}
        # Without `auto` the lock is the host's, so the sweep never opens it.
        await store.save(room_id, open=False, before=before, autoLocked=auto)
        frozen = [right for right in _restored(before) if right != "edit"]
        await client.set_grant(visitors, frozen, room_id, before.get("anonymous") is True)
        return
    if not current["workpieceId"]:
        raise not_sharing()
    if current["before"] is not None:
        await client.set_grant(
            visitors, _restored(current["before"]), room_id, current["before"].get("anonymous") is True
        )
    # Opening by the host starts the time without changes again; the sweep opening it does not.
    fresh = {} if auto else {"activeAt": _now().isoformat()}
    await store.save(room_id, open=True, before=None, autoLocked=False, **fresh)


async def set_joinable(host_id: str, joinable: bool) -> None:
    """Closes the link for new visitors or opens it again; whoever is already in stays, rights stay."""
    current = await own_share(host_id)
    if not current["workpieceId"]:
        raise not_sharing()
    await store.save(current["roomId"], joinable=joinable)


async def close(host_id: str) -> None:
    """Ends sharing: visitors out, workpieces out of the room and, if the collab settings say so, into the archive; the room and groups stay.

    Every step can be repeated, an aborted call is finished by a new one.
    """
    current = await own_share(host_id)
    room_id = current["roomId"]
    # Whoever is connected right now still has their working copy open; it goes only with their `leave`.
    here = await _connected(room_id)
    # Close first, so that nobody joins while cleaning up.
    await store.save(room_id, open=False)
    await _remove_visitors(current)
    await _remove_workpieces(current)
    # The copy of the host always goes, they have saved; those of the visitors only if they are no longer connected.
    # If CK does not answer, the visitors' copies stay, and the next share cleans them up.
    if here is None:
        await models.delete_room_models(room_id, host_id)
    else:
        await models.delete_room_models(room_id, except_owners=here - {host_id})
    # Before forgetting the IDs, so that a repeated call also catches up on archiving.
    await archive.archive_closed_share([current["workpieceId"], current["taskWorkpieceId"]])
    await store.save(
        room_id, workpieceId=None, taskWorkpieceId=None, before=None, autoLocked=False, ended=False, modelId=None, code=None
    )
