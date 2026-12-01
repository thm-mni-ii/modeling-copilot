"""Schemas for shared task collections and personal favorites."""

from datetime import datetime
from uuid import UUID

from pydantic import Field

from modeling_api.schemas.common import ApiSchema, Name


class TaskCollection(ApiSchema):
    id: UUID = Field(description="Stable collection identifier.")
    name: Name
    owner_id: str = Field(description="Creator of the collection; empty for system collections.")
    task_ids: list[UUID] = Field(description="Tasks in their collection order.")
    created_at: datetime = Field(description="UTC creation timestamp.")


class TaskFavorites(ApiSchema):
    task_ids: list[UUID] = Field(default_factory=list, description="Favorite tasks of the current user.")
    collection_ids: list[UUID] = Field(default_factory=list, description="Favorite collections of the current user.")


class TaskCollectionOverview(ApiSchema):
    collections: list[TaskCollection]
    favorites: TaskFavorites


class TaskOwnerLookup(ApiSchema):
    owner_ids: list[str] = Field(max_length=100)


class TaskCollectionName(ApiSchema):
    name: Name


class CreateTaskCollection(TaskCollectionName):
    task_ids: list[UUID] = Field(default_factory=list, max_length=1000, description="Initial tasks, e.g. of a duplicated collection.")


class TaskCollectionOrder(ApiSchema):
    task_ids: list[UUID] = Field(max_length=1000, description="All tasks of the collection in their new order.")
