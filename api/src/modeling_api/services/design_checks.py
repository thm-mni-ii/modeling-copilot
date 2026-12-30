"""Checks a design for weaknesses: from the tables alone, or also with the rows of its database; for administrators only.

The suspicions of the structure check are offered as wishes for the test data (services/test_data.py). The data check derives the
same suspicions again, with the same IDs, and verifies them with the stored rows and those the database rejected.
Rows change later, so MongoDB keeps every result with the rows that support it.
"""

from datetime import datetime
from typing import Literal
from uuid import uuid4

from modeling_api.core.auth import User
from modeling_api.core.errors import ApiError
from modeling_api.db.client import db
from modeling_api.db.store import Document, to_api, utcnow
from modeling_api.services import dagu, database_generations, guides, user_databases

WORKFLOW = "check-design"
STEP = "check_design"
CAPABILITY = "design-check"
# The check itself takes milliseconds; starting the workflow takes most of the time.
TIMEOUT_SECONDS = 90
# Types of own columns that the check treats like those of a derived schema.
SAME_TYPE = {"text": "varchar", "bigint": "integer", "smallint": "integer"}


async def start(generation_id: str, stage: Literal["structure", "data"], user: User) -> Document:
    tables = await current_tables(generation_id, user)
    if stage == "data":
        await database_generations.open_database(generation_id, user)
    built = await user_databases.active(user.id, generation_id)
    rows, runs = {}, []
    if stage == "data":
        rows, runs = await current_rows(user.id, tables), await _test_data(generation_id, user.id, _since(built))
    rejected = [entry for run in runs for entry in run["rejected"]]
    now, check_id = utcnow(), f"designcheck-{uuid4()}"
    encoded = guides.encode({"schema": "design-check-request/v1", "requestId": check_id, "stage": stage, "tables": tables, "rows": rows, "rejected": rejected})
    version = await dagu.workflow_version(WORKFLOW)
    await dagu.start_workflow(WORKFLOW, {"request": encoded}, run_id=check_id)
    result = await database_generations.workflow_result(WORKFLOW, STEP, CAPABILITY, check_id, TIMEOUT_SECONDS)
    check = {"_id": check_id, "ownerId": user.id, "generationId": generation_id, "stage": stage, "startedAt": now, "finishedAt": utcnow(),
             "workflowVersion": version, "testDataIds": [run["_id"] for run in runs], "rowCount": sum(map(len, rows.values())),
             "producer": result["producer"], "tablesHash": result["tablesHash"], "findings": result["findings"], "normalForms": result["normalForms"],
             # Without the rejected row its index would mean nothing once more test data is added.
             "rejections": [{**rejected[item["index"]], **{key: value for key, value in item.items() if key != "index"}} for item in result["rejections"]]}
    await db.design_checks.insert_one(check)
    return _view(check)


async def current_tables(generation_id: str, user: User) -> list[Document]:
    """The confirmed tables with their diagram elements; if their database exists, as they are there now."""
    generation = await database_generations._get(generation_id, user)
    tables = (await database_generations._finished_sql(generation))["steps"][0]["result"]["tables"]
    return _as_built(tables, await user_databases.tables(user.id)) if await user_databases.active(user.id, generation_id) else tables


async def latest(generation_id: str, user: User) -> list[Document]:
    """The newest check of each stage. Checks from before a reset or a new key no longer count."""
    await database_generations._get(generation_id, user)
    built = await user_databases.active(user.id, generation_id)
    queries = [{"stage": stage, "startedAt": {"$gt": _since(built)}} for stage in ("structure", "data")] if built else [{"stage": "structure"}]
    found = [await db.design_checks.find_one({"generationId": generation_id, "ownerId": user.id, **query}, sort=[("startedAt", -1)]) for query in queries]
    return [_view(check) for check in found if check]


def _view(check: Document) -> Document:
    return {key: value for key, value in to_api(check).items() if key in ("id", "stage", "startedAt", "rowCount", "findings", "rejections", "normalForms")}


def _since(built: Document) -> datetime:
    return built.get("keysChangedAt") or built["builtAt"]


def _as_built(confirmed: list[Document], current: list[Document]) -> list[Document]:
    """The confirmed tables with the keys, types and columns they have now; own tables have no counterpart in the diagram."""
    known = {table["name"]: table for table in confirmed}
    result = []
    for table in current:
        if not (origin := known.get(table["name"])):
            continue
        columns = {column["name"]: column for column in origin["columns"]}
        links = {tuple(link["columns"]): link["elementId"] for link in origin["foreignKeys"]}
        result.append({
            **origin, "primaryKey": table["primaryKey"], "uniques": table["uniques"],
            "foreignKeys": [{**link, "elementId": links.get(tuple(link["columns"]), origin["elementId"])} for link in table["foreignKeys"] if link["references"]["table"] in known],
            "columns": [{"label": column["name"], "technical": False, "elementId": origin["elementId"], **columns.get(column["name"], {}),
                         "name": column["name"], "type": SAME_TYPE.get(column["type"], column["type"]), "nullable": column["nullable"]} for column in table["columns"]]})
    return result


async def current_rows(owner_id: str, tables: list[Document]) -> dict[str, list[Document]]:
    result = {}
    for table in tables:
        found = await user_databases.rows(owner_id, table["name"])
        if found["truncated"]:
            raise ApiError(409, "DATABASE_TOO_LARGE", f'"{table["name"]}" has more than {user_databases.MAX_ROWS} rows. Delete some or reset the database.')
        result[table["name"]] = [dict(zip(found["columns"], row, strict=True)) for row in found["rows"]]
    if not any(result.values()):
        raise ApiError(409, "DATABASE_EMPTY", "The tables have no rows yet. Add some or generate test data first.")
    return result


async def _test_data(generation_id: str, owner_id: str, since: datetime) -> list[Document]:
    """Every run since then, because each one adds rows to those already there."""
    return await db.test_data.find(
        {"generationId": generation_id, "ownerId": owner_id, "state": "succeeded", "startedAt": {"$gt": since}}, {"rejected": 1}).sort("startedAt", 1).to_list(None)
