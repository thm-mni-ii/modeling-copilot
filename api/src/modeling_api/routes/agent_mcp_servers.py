"""Administration of the MCP servers whose tools agents can use."""

from typing import Annotated, Any

from fastapi import APIRouter, Path
from pydantic import BaseModel, Field

from modeling_api.routes.deps import CurrentUser
from modeling_api.services import agents

router = APIRouter(prefix="/agent-mcp-servers", tags=["Agent MCP servers"])


class ServerBody(BaseModel):
    server: dict[str, Any]


class SaveServer(ServerBody):
    revision: int = Field(ge=1)


@router.get("")
async def list_servers(user: CurrentUser):
    return await agents.manage(user, "GET", "/mcp-servers")


@router.post("", status_code=201, summary="Connect a server and load its tools")
async def create_server(body: ServerBody, user: CurrentUser):
    return await agents.manage(user, "POST", "/mcp-servers", {**body.model_dump(), "actor": user.id})


@router.put("/{server_id}", summary="Change a server and reload its tools")
async def save_server(server_id: Annotated[str, Path(pattern=r"^[a-z][a-z0-9]{1,19}$")], body: SaveServer, user: CurrentUser):
    return await agents.manage(user, "PUT", f"/mcp-servers/{server_id}", {**body.model_dump(), "actor": user.id})
