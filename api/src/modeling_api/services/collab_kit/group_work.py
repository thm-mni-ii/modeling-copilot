"""Group work in Collab-Kit: tutors create rooms from a list of participants.

Per group one room and one CK group in which everyone has the same rights, and per task one
model as when sharing: fixed CK task, workpiece for marks and notes, the model.
Rooms and groups carry `groupWork` instead of `share`, so sharing and the sweep do not see them.
A room belongs to a course; importing the same course again gives existing rooms only what
they lack: new people and models for new tasks. Nobody is removed.
When a course is over, it goes into the CK archive with all its rooms (`archive_course`) and comes back the same way (`restore_course`).
"""

import logging
from datetime import datetime, timezone
from typing import Any

from modeling_api.core.auth import User
from modeling_api.core.errors import ApiError
from modeling_api.services import fbs_users, models
from modeling_api.services.collab_kit import archive, client
from modeling_api.services.collab_kit.errors import CK_ARCHIVE_DISABLED, archive_disabled
from modeling_api.services.collab_kit.workpieces import MODEL_UNITS, TASK_FORMAT, create_model_workpiece, model_contract
from modeling_api.services.submissions import is_moderator, require

logger = logging.getLogger(__name__)

KEY = "groupWork"
# Everyone in the group sees, comments and edits; tasks, decisions and rights stay with the tutors.
MEMBER_RIGHTS = ["see", "speak", "edit"]


def _mark(item: dict[str, Any]) -> dict[str, Any]:
    """The import mark of a room or group, otherwise {}."""
    mark = (item.get("settings") or {}).get(KEY)
    return mark if isinstance(mark, dict) else {}


def same(text: str) -> str:
    """How course and group names are compared: case and whitespace do not matter."""
    return " ".join(text.split()).casefold()


def in_course(room: dict[str, Any], course: str) -> bool:
    """Whether an import created this room for the course."""
    return bool(_mark(room)) and same(str(_mark(room).get("course", ""))) == same(course)


async def existing_rooms(course: str) -> dict[str, dict[str, Any]]:
    """The rooms of earlier imports of this course per group name: room, CK group, members and the tasks that already have a model."""
    rooms = [room for room in await client.list_rooms() if in_course(room, course)]
    if not rooms:
        return {}
    groups = {_mark(group)["roomId"]: group for group in await client.list_groups() if "roomId" in _mark(group)}
    workpieces = {workpiece["_id"]: workpiece for workpiece in await client.list_workpieces()}
    found: dict[str, dict[str, Any]] = {}
    for room in rooms:
        group = groups.get(room["_id"])
        # Which tasks a room has is in the contract of its task workpieces; another release of the same task counts too.
        task_ids = {
            str(contract["taskVersion"]["taskId"])
            for workpiece_id in room.get("workpieces", [])
            if (contract := workpieces.get(workpiece_id, {}).get("contract", {})).get("format") == TASK_FORMAT and contract.get("taskVersion")
        }
        # If the same name exists twice, e.g. from before this check existed, the first one wins.
        found.setdefault(
            same(room["name"]),
            {
                "roomId": room["_id"],
                "groupId": group["_id"] if group else None,
                "members": set(group["members"]) if group else set(),
                "memberIds": list(group["members"]) if group else [],
                "taskIds": task_ids,
                "settings": group["settings"] if group else {},
            },
        )
    return found


async def plan(user: User, course: str, groups: list[dict[str, Any]], token: str | None) -> list[dict[str, Any]]:
    """What an import would do, without writing anything: per group a new room, or only the new people and missing tasks of the existing one."""
    require(is_moderator(user))
    ids = await fbs_users.ids_by_username(token)
    rooms = await existing_rooms(course)
    planned = []
    for group in groups:
        room = rooms.get(same(group["name"]))
        members = room["members"] if room else set()
        tasks = room["taskIds"] if room else set()
        # New people as username → FBS ID, without duplicates and without those already in.
        new = {name: ids[name] for name in group["usernames"] if name in ids and ids[name] not in members}
        planned.append(
            {
                "name": group["name"],
                "roomId": room["roomId"] if room else None,
                "groupId": room["groupId"] if room else None,
                "newMembers": list(new),
                "newMemberIds": list(new.values()),
                "memberIds": room["memberIds"] if room else [],
                "newTasks": [task for task in group["tasks"] if str(task["taskId"]) not in tasks],
                "missing": [name for name in group["usernames"] if name not in ids],
                "settings": room["settings"] if room else {},
            }
        )
    return planned


async def _ensure_group(entry: dict[str, Any], room_id: str) -> None:
    """Creates the group with its rights, or adds new people to the existing one; no person names are stored."""
    # A new room gets its group; so does an existing one whose group someone deleted by hand.
    if entry["groupId"] is None:
        ck_group = await client.create_group(entry["name"], entry["newMemberIds"], {KEY: {"roomId": room_id}})
        await client.set_grant(ck_group["_id"], MEMBER_RIGHTS, room_id)
        return
    for member in entry["newMemberIds"]:
        await client.add_member(entry["groupId"], member)


async def _list_members(room_id: str, member_ids: list[str]) -> None:
    """Adds the missing members to the list at the room. The browser colors people by their place in it, so
    the order stays and new ones go to the end."""
    # Read right before writing: CK replaces the settings as a whole, so everything else is sent along.
    room = await client.get_room(room_id)
    mark = _mark(room)
    listed = mark.get("members", [])
    complete = list(dict.fromkeys([*listed, *member_ids]))
    if complete != listed:
        await client.update_room_settings(room_id, {**room["settings"], KEY: {**mark, "members": complete}})


async def _add_models(room_id: str, references: list[dict[str, Any]], tasks: dict[tuple, dict[str, Any]]) -> list[str]:
    """Creates one model in the room per new task; returns the new models."""
    workpiece_ids = []
    for reference in references:
        # The languages go into the contract of the model, the rest into the CK task as when sharing.
        room_task = dict(tasks[(reference["taskId"], reference["versionId"])])
        languages = room_task.pop("workspaceLanguages")
        workpiece_id, _ = await create_model_workpiece(room_id, room_task["title"], model_contract(languages), MODEL_UNITS, room_task)
        workpiece_ids.append(workpiece_id)
    return workpiece_ids


async def create(user: User, course: str, groups: list[dict[str, Any]], token: str | None) -> list[dict[str, Any]]:
    """Carries out the plan: new rooms with group, rights and one model per task; existing ones get only what they lack.
    Whoever is missing in the FBS is not added and is listed in `missing`; whoever is missing from the list stays where they are."""
    planned = await plan(user, course, groups, token)
    # Each new task is loaded from the DB once, even if several groups work on it; an unknown release is a 404 before anything is created.
    references = {(task["taskId"], task["versionId"]): task for entry in planned for task in entry["newTasks"]}
    tasks = {key: await models.task_for_room(reference) for key, reference in references.items()}
    marker = {"course": course, "importedBy": user.id, "importedAt": datetime.now(timezone.utc).isoformat()}

    created = []
    for entry in planned:
        room_id = entry["roomId"] or (await client.create_room(entry["name"], {KEY: {**marker, "members": entry["newMemberIds"]}}))["_id"]
        await _ensure_group(entry, room_id)
        # A new room has its list already; an existing one gets who joins now, and once all who joined before the list.
        if entry["roomId"]:
            await _list_members(room_id, [*entry["memberIds"], *entry["newMemberIds"]])
        workpiece_ids = await _add_models(room_id, entry["newTasks"], tasks)
        created.append(
            {
                "name": entry["name"],
                "roomId": room_id,
                "created": entry["roomId"] is None,
                "addedMembers": entry["newMembers"],
                "workpieceIds": workpiece_ids,
                "missing": entry["missing"],
            }
        )
    return created


async def archive_course(user: User, course: str) -> dict[str, Any]:
    """Puts all rooms of a course into the CK archive: per room its workpieces, its group, then the room.

    Workpieces first, since an archived room would leave them live without a room; CK remembers their room and
    puts them back on restore, whatever the order of restoring. A workpiece that also lies in a room outside
    the course stays live there. If one fails, group and room stay;
    a new call finishes the rest, since it no longer finds archived rooms.
    """
    require(is_moderator(user))
    if not await archive.enabled():
        raise archive_disabled()
    reason = f"course archived: {course}"
    rooms = await client.list_rooms()
    ours = [room for room in rooms if in_course(room, course)]
    ids = {room["_id"] for room in ours}
    elsewhere = {workpiece_id for room in rooms if room["_id"] not in ids for workpiece_id in room.get("workpieces", [])}
    groups = [group for group in await client.list_groups() if _mark(group).get("roomId") in ids]
    done = {"rooms": 0, "groups": 0, "workpieces": 0, "failed": []}
    for room in ours:
        try:
            for workpiece_id in room.get("workpieces", []):
                if workpiece_id not in elsewhere:
                    await client.archive_workpiece(workpiece_id, reason)
                    done["workpieces"] += 1
            for group in groups:
                if _mark(group)["roomId"] == room["_id"]:
                    await client.archive_group(group["_id"], reason)
                    done["groups"] += 1
            await client.archive_room(room["_id"], reason)
            done["rooms"] += 1
        except ApiError as error:
            # With the archive off on the CK server no room will go: say so instead of failing every one.
            if error.code == CK_ARCHIVE_DISABLED:
                raise
            # 409 while CK is moving part of it, or CK does not answer: the room stays for a new call.
            logger.warning("Room %s of course %s could not be archived.", room["_id"], course, exc_info=True)
            done["failed"].append(room["name"])
    return done


async def restore_course(user: User, course: str) -> dict[str, Any]:
    """Brings back what `archive_course` put into the archive for this course: rooms and groups, then the models.

    The entries are found by their reason ("course archived: <course>"), compared without case and extra spaces
    like the course itself. CK puts a workpiece back into the rooms it was in, whatever the order. An entry CK
    refuses stays archived and is listed; a new call finishes it.
    """
    require(is_moderator(user))
    if not await archive.enabled():
        raise archive_disabled()
    prefix = "course archived: "
    entries = [
        entry
        for entry in await client.list_archive()
        if str(entry.get("reason") or "").startswith(prefix) and same(str(entry["reason"])[len(prefix) :]) == same(course)
    ]
    done = {"rooms": 0, "groups": 0, "workpieces": 0, "failed": []}
    for kind in ("room", "group", "workpiece"):
        for entry in (entry for entry in entries if entry.get("kind") == kind):
            try:
                await client.restore_archived(entry["_id"])
                done[f"{kind}s"] += 1
            except ApiError as error:
                if error.code == CK_ARCHIVE_DISABLED:
                    raise
                logger.warning("Archive entry %s of course %s could not be restored.", entry["_id"], course, exc_info=True)
                done["failed"].append(entry.get("name") or entry["_id"])
    return done


async def _imported_room(room_id: str) -> dict[str, Any]:
    """The room, if an import created it; otherwise 404, so these calls touch no other room."""
    room = next((room for room in await client.list_rooms() if room["_id"] == room_id), None)
    if room is None or not _mark(room):
        raise ApiError(404, "GROUP_ROOM_NOT_FOUND", "This room does not come from group work.")
    return room


async def rename_course(user: User, course: str, name: str) -> int:
    """Writes a new course name into the mark of every live room of the course; returns how many rooms.
    A name another course has is refused, since the courses would merge. Archived rooms keep the old name:
    they come back under the name they were archived with."""
    require(is_moderator(user))
    rooms = await client.list_rooms()
    ours = [room for room in rooms if in_course(room, course)]
    if not ours:
        raise ApiError(404, "GROUP_COURSE_NOT_FOUND", "This course does not exist.")
    if same(name) != same(course) and any(in_course(room, name) for room in rooms):
        raise ApiError(409, "GROUP_COURSE_EXISTS", "A course of this name exists already.")
    for room in ours:
        # Read right before writing: CK replaces the settings as a whole, so everything else is sent along.
        fresh = await client.get_room(room["_id"])
        await client.update_room_settings(room["_id"], {**fresh["settings"], KEY: {**_mark(fresh), "course": name}})
    return len(ours)


async def rename_group(user: User, room_id: str, name: str) -> None:
    """Renames the room of an imported group and its CK group, which carry the same name.
    A name another group of the course has is refused; imports find existing rooms by it."""
    require(is_moderator(user))
    rooms = await client.list_rooms()
    room = next((room for room in rooms if room["_id"] == room_id), None)
    if room is None or not _mark(room):
        raise ApiError(404, "GROUP_ROOM_NOT_FOUND", "This room does not come from group work.")
    course = str(_mark(room).get("course", ""))
    if same(name) != same(room["name"]) and any(other["_id"] != room_id and in_course(other, course) and same(other["name"]) == same(name) for other in rooms):
        raise ApiError(409, "GROUP_EXISTS", "This course has a group of this name already.")
    await client.rename_room(room_id, name)
    group = next((group for group in await client.list_groups() if _mark(group).get("roomId") == room_id), None)
    if group is not None:
        await client.rename_group(group["_id"], name)


async def remove_member(user: User, room_id: str, member_id: str) -> None:
    """Takes one person out of the group of an imported room; what they did in the room stays.
    The member list at the room keeps them, so the others keep their colors and they get theirs back on return."""
    require(is_moderator(user))
    await _imported_room(room_id)
    group = next((group for group in await client.list_groups() if _mark(group).get("roomId") == room_id), None)
    if group is None or member_id not in group.get("members", []):
        raise ApiError(404, "GROUP_MEMBER_NOT_FOUND", "This person is not in the group of the room.")
    await client.remove_member(group["_id"], member_id)


async def archive_model(user: User, room_id: str, workpiece_id: str) -> int:
    """Puts one model of an imported room into the CK archive, with the workpiece of its task, so the task can be
    added again; both are restored on their own in the archive, back into the room. Returns how many went."""
    require(is_moderator(user))
    if not await archive.enabled():
        raise archive_disabled()
    room = await _imported_room(room_id)
    if workpiece_id not in room.get("workpieces", []):
        raise ApiError(404, "GROUP_MODEL_NOT_FOUND", "This model is not in the room.")
    workpiece = next((item for item in await client.list_workpieces() if item["_id"] == workpiece_id), {})
    task_workpiece_id = ((workpiece.get("contract") or {}).get("task") or {}).get("workpieceId")
    reason = "removed from group work"
    await client.archive_workpiece(workpiece_id, reason)
    if task_workpiece_id in room.get("workpieces", []):
        await client.archive_workpiece(task_workpiece_id, reason)
        return 2
    return 1
