from typing import Any

from langgraph.checkpoint.mongodb import MongoDBSaver
from langgraph.store.mongodb import MongoDBStore
from pymongo import MongoClient

from .builder import Resources
from .definitions import Definition
from .mcp_servers import mcp_registry
from .settings import Settings
from .tools import TOOLS

MCP_SERVERS = "agent_mcp_servers"
NOTES = "agent_notes"


def create_resources(settings: Settings, definition: Definition, owner_id: str | None, test: bool = False) -> Resources:
    """Everything a session needs: tools of the connected servers, checkpoints, and notes per user and agent."""
    client: MongoClient[Any] = MongoClient(settings.mongodb_uri, tz_aware=True)
    db = client[settings.agents_database]
    return Resources(
        tools=TOOLS | mcp_registry(list(db[MCP_SERVERS].find())),
        checkpointer=MongoDBSaver(client, db_name=settings.agents_database),
        store=MongoDBStore(db[NOTES]),
        # Tests from the editor must not change what a published agent remembers.
        notes_namespace=(owner_id or "local", definition.id, *(["test"] if test else [])),
    )
