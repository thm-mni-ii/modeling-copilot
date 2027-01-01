"""Authenticated endpoints of the agent editor; everything except the published list needs administrator access."""

from typing import Annotated, Any

from fastapi import APIRouter, Path
from pydantic import BaseModel, Field

from modeling_api.routes.deps import CurrentUser
from modeling_api.services import agents

router = APIRouter(prefix="/agent-definitions", tags=["Agent definitions"])

DefinitionId = Annotated[str, Path(pattern=r"^[a-z][a-z0-9-]{1,59}$")]
Version = Annotated[int, Path(ge=1)]


class DefinitionBody(BaseModel):
    definition: dict[str, Any]


class Change(BaseModel):
    revision: int = Field(ge=1)


class SaveDraft(Change):
    definition: dict[str, Any]


class Archive(Change):
    archived: bool


@router.get("")
async def list_definitions(user: CurrentUser):
    return await agents.manage_definitions(user, "GET")


@router.post("", status_code=201)
async def create_definition(body: DefinitionBody, user: CurrentUser):
    return await agents.manage_definitions(user, "POST", body={"definition": body.definition, "actor": user.id})


# Fixed paths are declared before `/{definition_id}`.
@router.get("/published", summary="Agents that a user can start")
async def list_published_definitions(user: CurrentUser):
    return await agents.list_published_definitions()


@router.get("/catalog", summary="Models and tools the editor can choose from")
async def definition_catalog(user: CurrentUser):
    return await agents.manage_definitions(user, "GET", "/catalog")


@router.post("/check", summary="List what keeps an unsaved definition from running")
async def check_definition(body: DefinitionBody, user: CurrentUser):
    return await agents.manage_definitions(user, "POST", "/check", body.definition)


@router.get("/{definition_id}")
async def get_definition(definition_id: DefinitionId, user: CurrentUser):
    return await agents.manage_definitions(user, "GET", f"/{definition_id}")


@router.put("/{definition_id}/draft")
async def save_draft(definition_id: DefinitionId, body: SaveDraft, user: CurrentUser):
    payload = {**body.model_dump(), "actor": user.id}
    return await agents.manage_definitions(user, "PUT", f"/{definition_id}/draft", payload)


@router.post("/{definition_id}/publish", summary="Freeze the saved draft as a new version and activate it")
async def publish_definition(definition_id: DefinitionId, body: Change, user: CurrentUser):
    payload = {**body.model_dump(), "actor": user.id}
    return await agents.manage_definitions(user, "POST", f"/{definition_id}/publish", payload)


@router.post("/{definition_id}/archived")
async def archive_definition(definition_id: DefinitionId, body: Archive, user: CurrentUser):
    payload = {**body.model_dump(), "actor": user.id}
    return await agents.manage_definitions(user, "POST", f"/{definition_id}/archived", payload)


@router.get("/{definition_id}/versions/{version}")
async def get_version(definition_id: DefinitionId, version: Version, user: CurrentUser):
    return await agents.manage_definitions(user, "GET", f"/{definition_id}/versions/{version}")


@router.post("/{definition_id}/versions/{version}/activate")
async def activate_version(definition_id: DefinitionId, version: Version, body: Change, user: CurrentUser):
    payload = {**body.model_dump(), "actor": user.id}
    return await agents.manage_definitions(user, "POST", f"/{definition_id}/versions/{version}/activate", payload)
