"""HTTP endpoints for task collections and personal favorites."""

from uuid import UUID

from fastapi import APIRouter, Response

from modeling_api.routes.deps import CurrentBearer, CurrentUser, created_response
from modeling_api.schemas.task_collections import (
    CreateTaskCollection,
    TaskCollection,
    TaskCollectionName,
    TaskCollectionOrder,
    TaskCollectionOverview,
    TaskOwnerLookup,
)
from modeling_api.services import task_collections as service

router = APIRouter(tags=["Task collections"])


@router.get("/task-collections", summary="List visible task collections and own favorites")
async def list_collections(user: CurrentUser) -> TaskCollectionOverview:
    return TaskCollectionOverview.model_validate(await service.overview(user))


@router.post("/task-owners/names", summary="Resolve display names for task and collection owners")
async def task_owner_names(body: TaskOwnerLookup, user: CurrentUser, token: CurrentBearer) -> dict[str, str]:
    return await service.owner_names(body.owner_ids, user, token)


@router.post("/task-collections", status_code=201, summary="Create a task collection")
async def create_collection(body: CreateTaskCollection, user: CurrentUser, response: Response) -> TaskCollection:
    result = await service.create(body.name, body.task_ids, user)
    created_response(response, result, "task-collections")
    return TaskCollection.model_validate(result)


@router.patch("/task-collections/{collection_id}", status_code=204, summary="Rename an own collection")
async def rename_collection(collection_id: UUID, body: TaskCollectionName, user: CurrentUser) -> None:
    await service.rename(collection_id, body.name, user)


@router.delete("/task-collections/{collection_id}", status_code=204, summary="Delete an own collection")
async def delete_collection(collection_id: UUID, user: CurrentUser) -> None:
    await service.delete(collection_id, user)


@router.put("/task-collections/{collection_id}/order", status_code=204, summary="Reorder the tasks")
async def reorder_collection(collection_id: UUID, body: TaskCollectionOrder, user: CurrentUser) -> None:
    await service.reorder(collection_id, body.task_ids, user)


@router.put("/task-collections/{collection_id}/tasks/{task_id}", status_code=204, summary="Add a task")
async def add_task(collection_id: UUID, task_id: UUID, user: CurrentUser) -> None:
    await service.set_task(collection_id, task_id, True, user)


@router.delete("/task-collections/{collection_id}/tasks/{task_id}", status_code=204, summary="Remove a task")
async def remove_task(collection_id: UUID, task_id: UUID, user: CurrentUser) -> None:
    await service.set_task(collection_id, task_id, False, user)


@router.put("/task-favorites/{kind}/{item_id}", status_code=204, summary="Mark a personal favorite")
async def add_favorite(kind: service.FavoriteKind, item_id: UUID, user: CurrentUser) -> None:
    await service.set_favorite(kind, item_id, True, user)


@router.delete("/task-favorites/{kind}/{item_id}", status_code=204, summary="Unmark a personal favorite")
async def remove_favorite(kind: service.FavoriteKind, item_id: UUID, user: CurrentUser) -> None:
    await service.set_favorite(kind, item_id, False, user)
