"""HTTP endpoints for group work in Collab-Kit."""

from fastapi import APIRouter

from modeling_api.routes.deps import CurrentBearer, CurrentUser
from modeling_api.schemas.group_work import (
    ArchiveGroupModel,
    ArchiveGroupWork,
    CreateGroupWork,
    GroupModelArchived,
    GroupWorkArchived,
    GroupWorkCourseRenamed,
    GroupWorkPlan,
    GroupWorkRestored,
    GroupWorkResult,
    RemoveGroupMember,
    RenameGroupWorkCourse,
    RenameGroupWorkGroup,
    RestoreGroupWork,
)
from modeling_api.services.collab_kit import group_work as service

router = APIRouter(prefix="/group-work", tags=["Group work"])


@router.post(
    "/preview",
    summary="Preview group work",
    description=(
        "Tells what creating the group work would do, without writing anything: per group "
        "whether its course already has a room of that name, and if so which members and tasks "
        "it lacks. Members are found by their login name in the Feedbacksystem with the caller's "
        "token. Only moderators may call it."
    ),
    response_description="What each group would get.",
)
async def preview_group_work(body: CreateGroupWork, user: CurrentUser, token: CurrentBearer) -> GroupWorkPlan:
    groups = [group.model_dump(mode="json", by_alias=True) for group in body.groups]
    planned = await service.plan(user, body.course, groups, token)
    # Only creating needs the group and the member IDs; the browser gets the login names.
    shown = ("name", "roomId", "newMembers", "newTasks", "missing")
    return GroupWorkPlan.model_validate({"rooms": [{key: entry[key] for key in shown} for entry in planned]})


@router.post(
    "",
    summary="Create rooms for group work",
    description=(
        "Creates one Collab-Kit room per group of the course, with a group in which every member "
        "may see, comment and edit, and one model per task as sharing creates it: the fixed task "
        "text, a workpiece for marks and notes, and the model. A group whose course already has a "
        "room of that name gets only what it lacks: new members, and models for new tasks; nobody "
        "is removed. Whoever has no account in the Feedbacksystem is left out and listed. Only "
        "moderators may call it."
    ),
    response_description="The rooms created or completed, and the login names not found.",
    status_code=201,
)
async def create_group_work(body: CreateGroupWork, user: CurrentUser, token: CurrentBearer) -> GroupWorkResult:
    groups = [group.model_dump(mode="json", by_alias=True) for group in body.groups]
    return GroupWorkResult.model_validate({"rooms": await service.create(user, body.course, groups, token)})


@router.post(
    "/archive",
    summary="Archive the group work of a course",
    description=(
        "Moves every room of the course into the archive of Collab-Kit: first its models and tasks, "
        "then its group, then the room. A workpiece that also lies in a room outside the course stays. "
        "Each part is restored on its own in the archive, back into its room. A room whose parts "
        "Collab-Kit refuses stays live and is listed; calling again finishes it. Only moderators may "
        "call it, and only while the archive is on in the collab settings."
    ),
    response_description="How much went to the archive, and the rooms left live.",
)
async def archive_group_work(body: ArchiveGroupWork, user: CurrentUser) -> GroupWorkArchived:
    return GroupWorkArchived.model_validate(await service.archive_course(user, body.course))


@router.post(
    "/restore",
    summary="Restore the group work of a course",
    description=(
        "Brings back what was archived with the course: its rooms and groups, then its models and tasks, "
        "each into its place. An entry Collab-Kit refuses stays in the archive and is listed; calling again "
        "finishes it. Only moderators may call it, and only while the archive is on in the collab settings."
    ),
    response_description="How much came back, and the entries still in the archive.",
)
async def restore_group_work(body: RestoreGroupWork, user: CurrentUser) -> GroupWorkRestored:
    return GroupWorkRestored.model_validate(await service.restore_course(user, body.course))


@router.post(
    "/rename-course",
    summary="Rename a course of group work",
    description=(
        "Writes the new name into every live room of the course. A name that another course has is refused, "
        "since the courses would merge. Rooms in the archive keep the name they were archived with. "
        "Only moderators may call it."
    ),
    response_description="How many rooms carry the new name.",
)
async def rename_group_work_course(body: RenameGroupWorkCourse, user: CurrentUser) -> GroupWorkCourseRenamed:
    return GroupWorkCourseRenamed(rooms=await service.rename_course(user, body.course, body.new_name))


@router.post(
    "/rename-group",
    summary="Rename a group of group work",
    description=(
        "Renames the room of an imported group and its Collab-Kit group. A name that another group of the "
        "course has is refused. Only moderators may call it."
    ),
    status_code=204,
)
async def rename_group_work_group(body: RenameGroupWorkGroup, user: CurrentUser) -> None:
    await service.rename_group(user, body.room_id, body.new_name)


@router.post(
    "/remove-member",
    summary="Remove a person from a group room",
    description=(
        "Takes one person out of the Collab-Kit group of a room from group work. What they did in the room "
        "stays; the member list at the room keeps them, so colors do not shift. Only moderators may call it."
    ),
    status_code=204,
)
async def remove_group_member(body: RemoveGroupMember, user: CurrentUser) -> None:
    await service.remove_member(user, body.room_id, body.member_id)


@router.post(
    "/archive-model",
    summary="Archive a model of a group room",
    description=(
        "Moves one model of a room from group work into the archive of Collab-Kit, with the workpiece of its "
        "task, so the task can be added to the room again. Both are restored in the archive, back into the room. "
        "Only moderators may call it, and only while the archive is on in the collab settings."
    ),
    response_description="How many workpieces went to the archive.",
)
async def archive_group_model(body: ArchiveGroupModel, user: CurrentUser) -> GroupModelArchived:
    return GroupModelArchived(workpieces=await service.archive_model(user, body.room_id, body.workpiece_id))
