"""Task collections are visible to all administrators and editable only by their creator.

System collections have an empty owner ID and are therefore read-only. Favorites are personal.
"""

from typing import Literal
from uuid import UUID

from modeling_api.core.auth import User
from modeling_api.core.errors import ApiError, conflict, not_found
from modeling_api.db.client import db
from modeling_api.db.store import Document, get_or_404, insert, sort_stages, to_api

FavoriteKind = Literal["tasks", "collections"]
_FAVORITES = {"tasks": (db.task, "taskIds"), "collections": (db.task_collections, "collectionIds")}


def _require_admin(user: User) -> None:
    if not user.is_admin:
        raise ApiError(403, "FORBIDDEN", "This action requires administrator access.")


async def _require_owner(collection_id: UUID, user: User) -> Document:
    _require_admin(user)
    collection = await get_or_404(db.task_collections, str(collection_id))
    if collection["ownerId"] != user.id:
        raise ApiError(403, "FORBIDDEN", "Only the creator can change this collection.")
    return collection


async def overview(user: User) -> Document:
    _require_admin(user)
    cursor = await db.task_collections.aggregate(sort_stages("name", descending=False, identifier_desc=False))
    favorites = await db.task_favorites.find_one({"_id": user.id}, {"_id": 0})
    return {"collections": [to_api(item) async for item in cursor], "favorites": favorites or {}}


async def create(name: str, task_ids: list[UUID], user: User) -> Document:
    _require_admin(user)
    identifiers = list(dict.fromkeys(str(task_id) for task_id in task_ids))
    if await db.task.count_documents({"_id": {"$in": identifiers}}) != len(identifiers):
        raise not_found()
    return await insert(db.task_collections, {"name": name.strip(), "ownerId": user.id, "taskIds": identifiers})


async def reorder(collection_id: UUID, task_ids: list[UUID], user: User) -> None:
    current = (await _require_owner(collection_id, user))["taskIds"]
    ordered = [str(task_id) for task_id in task_ids]
    if sorted(ordered) != sorted(current):
        raise conflict()
    # Matching the previous list keeps a concurrent add or removal from being overwritten.
    result = await db.task_collections.update_one(
        {"_id": str(collection_id), "taskIds": current}, {"$set": {"taskIds": ordered}},
    )
    if not result.matched_count:
        raise conflict()


async def rename(collection_id: UUID, name: str, user: User) -> None:
    await _require_owner(collection_id, user)
    await db.task_collections.update_one({"_id": str(collection_id)}, {"$set": {"name": name.strip()}})


async def delete(collection_id: UUID, user: User) -> None:
    await _require_owner(collection_id, user)
    await db.task_collections.delete_one({"_id": str(collection_id)})
    await db.task_favorites.update_many({}, {"$pull": {"collectionIds": str(collection_id)}})


async def set_task(collection_id: UUID, task_id: UUID, included: bool, user: User) -> None:
    await _require_owner(collection_id, user)
    if included:
        await get_or_404(db.task, str(task_id))
    operator = "$addToSet" if included else "$pull"
    await db.task_collections.update_one({"_id": str(collection_id)}, {operator: {"taskIds": str(task_id)}})


async def set_favorite(kind: FavoriteKind, item_id: UUID, favorite: bool, user: User) -> None:
    _require_admin(user)
    target, field = _FAVORITES[kind]
    if favorite:
        await get_or_404(target, str(item_id))
    await db.task_favorites.update_one(
        {"_id": user.id},
        {"$addToSet" if favorite else "$pull": {field: str(item_id)}},
        upsert=favorite,
    )
