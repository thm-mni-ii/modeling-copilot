"""HTTP endpoints for the shared task catalog."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response

from modeling_api.core.errors import ApiError
from modeling_api.routes.deps import CurrentUser, Limit, Skip, created_response
from modeling_api.schemas.common import Page
from modeling_api.schemas.guides import GuideCheckState, GuideStepId
from modeling_api.schemas.models import ModelVersion
from modeling_api.schemas.tasks import (
    CreateTask,
    CreateTaskVersion,
    PublishPreview,
    StartDraftGuideCheck,
    Task,
    TaskUsage,
    TaskVersion,
    TaskVersionInfo,
    TaskVisibility,
    UpdateTask,
)
from modeling_api.services import guides, task_publishing, tasks as service

router = APIRouter(prefix="/tasks", tags=["Tasks"])


@router.get(
    "",
    summary="List tasks",
    description=(
        "Lists the shared task catalog. Non-administrators only receive active, published tasks; "
        "administrators may filter by ownership, archive state, and visibility."
    ),
    response_description="A paginated list of task identities.",
)
async def list_tasks(
    user: CurrentUser,
    skip: Skip = 0,
    limit: Limit = 20,
    q: Annotated[
        str | None,
        Query(max_length=256, description="Case-insensitive task-name search."),
    ] = None,
    archived: bool = Query(default=False, description="Return archived tasks instead of active tasks."),
    mine: bool = Query(default=False, description="Return only tasks owned by the authenticated user."),
    visibility: TaskVisibility | None = Query(
        default=None,
        description="Administrator-only visibility filter.",
    ),
) -> Page[Task]:
    return Page[Task].model_validate(
        await service.list_tasks(skip, limit, user, q, archived, mine, visibility)
    )


@router.post(
    "",
    status_code=201,
    summary="Create or branch a task",
    description=(
        "Creates an empty task, or copies an existing task version into the new task as its first "
        "checkpoint. Administrator access is required."
    ),
    response_description="The created task identity.",
)
async def create_task(body: CreateTask, response: Response, user: CurrentUser) -> Task:
    result = await service.create_task(body, user)
    created_response(response, result, "tasks")
    return Task.model_validate(result)


@router.get(
    "/{task_id}",
    summary="Get a task",
    description=(
        "Returns published tasks and private tasks referenced by an accessible learning path. "
        "Administrators can access all tasks."
    ),
    response_description="The requested task identity and publication metadata.",
)
async def get_task(task_id: UUID, user: CurrentUser) -> Task:
    return Task.model_validate(await service.get_task(task_id, user))


@router.patch(
    "/{task_id}",
    summary="Update task metadata",
    description="Renames, archives, restores, publishes, or privatizes a task. Administrator access is required.",
    response_description="The updated task.",
)
async def update_task(task_id: UUID, body: UpdateTask, user: CurrentUser) -> Task:
    return Task.model_validate(await service.update_task(task_id, body, user))


@router.get(
    "/{task_id}/versions",
    summary="List task versions",
    description=(
        "Administrators receive checkpoints and releases; other users receive releases only. "
        "Private tasks expose only releases referenced by accessible learning paths."
    ),
    response_description="A paginated list of task-version metadata without task data.",
)
async def list_versions(
    task_id: UUID,
    user: CurrentUser,
    skip: Skip = 0,
    limit: Limit = 20,
) -> Page[TaskVersionInfo]:
    return Page[TaskVersionInfo].model_validate(
        await service.list_versions(task_id, skip, limit, user)
    )


@router.post(
    "/{task_id}/versions",
    status_code=201,
    summary="Create a task version",
    description=(
        "Creates the next checkpoint or release after validating language references, inline task "
        "references, and sample solutions. Administrator access is required."
    ),
    response_description="The created task version.",
)
async def create_version(
    task_id: UUID,
    body: CreateTaskVersion,
    user: CurrentUser,
) -> TaskVersion:
    return TaskVersion.model_validate(await service.create_version(task_id, body, user))


@router.post(
    "/{task_id}/publish-preview",
    summary="Preview the consequences of publishing",
    description="Validates the submitted release like publishing would and reports what it means for begun work and "
                "learning paths. Nothing is stored. Administrator access is required.",
)
async def preview_publishing(task_id: UUID, body: CreateTaskVersion, user: CurrentUser) -> PublishPreview:
    return PublishPreview.model_validate(await task_publishing.preview(task_id, body, user))


@router.get(
    "/{task_id}/usage",
    summary="Count begun models by release",
    description="Administrator access is required.",
)
async def get_usage(task_id: UUID, user: CurrentUser) -> list[TaskUsage]:
    if not user.is_admin:
        raise ApiError(403, "FORBIDDEN", "This action requires administrator access.")
    return [TaskUsage.model_validate(row) for row in await task_publishing.usage(str(task_id))]


@router.get(
    "/{task_id}/versions/{version_id}",
    summary="Get a task version",
    description=(
        "Non-administrators can retrieve releases only. Private task releases must be "
        "referenced by an accessible learning path."
    ),
    response_description="The complete task version including task data.",
)
async def get_version(
    task_id: UUID,
    version_id: UUID,
    user: CurrentUser,
    variant: Annotated[
        GuideStepId | Literal[""] | None,
        Query(description="Return the text and start model of this variant; empty for the complete task. "
                          "Omitted, learners receive the default variant of the release, if it has one."),
    ] = None,
) -> TaskVersion:
    version = await service.get_assigned_version(task_id, version_id, user, variant)
    version["evaluationAvailable"] = bool(version["data"].get("sampleSolutions"))
    if not user.is_admin:
        # Sample-solution references are evaluation inputs; learners must not be able to address them.
        version["data"]["sampleSolutions"] = []
        version["data"]["variants"] = []
    return TaskVersion.model_validate(version)


@router.post(
    "/{task_id}/guide-checks",
    status_code=202,
    summary="Check a guided step in a test run",
    description="Checks a drawing against the submitted, possibly unsaved task content. Administrator access is required.",
)
async def start_guide_check(task_id: UUID, body: StartDraftGuideCheck, user: CurrentUser) -> GuideCheckState:
    return await guides.start_draft_check(task_id, body, user)


@router.get("/{task_id}/guide-checks/{check_id}", summary="Get a check of a test run")
async def get_guide_check(task_id: UUID, check_id: str, user: CurrentUser) -> GuideCheckState:
    return await guides.get_draft_check(task_id, check_id, user)


@router.get(
    "/{task_id}/versions/{version_id}/sample-solutions/{model_id}/{model_version_id}",
    summary="Get a sample solution",
    description=(
        "Returns a released model version only when it is explicitly referenced by the requested "
        "task release."
    ),
    response_description="The complete, materialized sample-solution model version.",
)
async def get_sample_solution(
    task_id: UUID,
    version_id: UUID,
    model_id: UUID,
    model_version_id: UUID,
    user: CurrentUser,
) -> ModelVersion:
    if not user.is_admin:
        raise ApiError(403, "FORBIDDEN", "Sample solutions require administrator access.")
    return ModelVersion.model_validate(
        await service.get_sample_solution(task_id, version_id, model_id, model_version_id, user)
    )
