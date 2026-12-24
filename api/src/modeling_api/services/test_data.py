"""Fills the database of a person with rows that a language model wrote; for administrators only.

A run cannot be repeated exactly. MongoDB therefore keeps the request, the model, its plan and every row, including
those the database rejected: a realistic row that does not fit is a finding about the design, so nothing repairs it.
"""

import asyncio
import logging
import time
from datetime import timedelta
from uuid import uuid4

import httpx

from modeling_api.core.auth import User
from modeling_api.core.config import settings
from modeling_api.core.errors import ApiError
from modeling_api.db.client import db
from modeling_api.db.store import Document, to_api, utcnow
from modeling_api.schemas.database_generations import TestDataRequest
from modeling_api.services import dagu, database_generations, evaluations, guides, user_databases

logger = logging.getLogger(__name__)

WORKFLOW = "generate-test-data"
STEP = "generate_rows"
CAPABILITY = "test-data"
# A little longer than the workflow allows the service.
TIMEOUT = timedelta(minutes=65)
INSERT_TIMEOUT = timedelta(minutes=5)
OPEN = ("running", "inserting")
MODELS_SECONDS = 60

_models: tuple[float, list[str]] = (0, [])


async def models() -> Document:
    """The offer of the AI server changes; asked at most once a minute, because the server is shared."""
    global _models
    if not (settings.ai_server_url and settings.ai_server_token):
        return {"models": [], "message": "The AI server is not set up."}
    until, names = _models
    if time.monotonic() >= until:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(f"{settings.ai_server_url.rstrip('/')}/models", headers={"Authorization": f"Bearer {settings.ai_server_token}"})
                response.raise_for_status()
                names = [model["id"] for model in response.json()["data"] if "embedding" not in model["id"].lower()]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            logger.warning("The AI server did not list its models: %s", type(error).__name__)
            names = []
        _models = (time.monotonic() + MODELS_SECONDS, names)
    return {"models": names, "message": None if names else "The AI server offers no model at the moment."}


async def start(generation_id: str, body: TestDataRequest, user: User) -> Document:
    await database_generations.open_database(generation_id, user)
    current = await latest(generation_id, user)
    if current and current["state"] == "running":
        raise ApiError(409, "TEST_DATA_RUNNING", "Test data is already being generated.")
    if body.model and body.model not in (await models())["models"]:
        raise ApiError(409, "MODEL_NOT_AVAILABLE", "The AI server does not offer this model at the moment. Choose another one.")
    tables = [table for table in await user_databases.tables(user.id) if not table["view"]]
    if not tables:
        raise ApiError(409, "DATABASE_EMPTY", "The database has no tables.")
    existing = {}
    for table in tables:
        rows = await user_databases.rows(user.id, table["name"])
        if rows["truncated"]:
            raise ApiError(409, "DATABASE_TOO_LARGE", f'"{table["name"]}" already has more than {user_databases.MAX_ROWS} rows. Delete some or reset the database.')
        existing[table["name"]] = [dict(zip(rows["columns"], row, strict=True)) for row in rows["rows"]]
    now, run_id = utcnow(), f"testdata-{uuid4()}"
    request = body.model_dump(by_alias=True)
    encoded = guides.encode({"schema": "test-data-request/v1", "requestId": run_id, "today": now.date().isoformat(),
                             "seed": now.microsecond, "tables": tables, "existing": existing, **request})
    run = {"_id": run_id, "ownerId": user.id, "generationId": generation_id, "startedAt": now, "state": "running", "request": request,
           "tables": tables, "workflowVersion": await dagu.workflow_version(WORKFLOW)}
    await db.test_data.insert_one(run)
    try:
        await dagu.start_workflow(WORKFLOW, {"request": encoded}, run_id=run_id)
    except ApiError as error:
        await _end(run_id, "failed", message=error.message)
        raise
    _follow(run_id)
    return _view(run)


async def latest(generation_id: str, user: User) -> Document | None:
    run = await db.test_data.find_one({"generationId": generation_id, "ownerId": user.id}, sort=[("startedAt", -1)])
    if run and run["state"] in OPEN:
        # After a restart nobody follows the run any more.
        _follow(run["_id"])
    return _view(run) if run else None


def _view(run: Document) -> Document:
    fields = ("id", "startedAt", "finishedAt", "request", "message", "inserted", "rejected")
    view = {key: value for key, value in to_api(run).items() if key in fields}
    return {**view, "state": "running" if run["state"] in OPEN else run["state"], "model": (run.get("producer") or {}).get("model", {}).get("name")}


_tasks: dict[str, asyncio.Task] = {}


def _follow(run_id: str) -> None:
    if run_id not in _tasks:
        _tasks[run_id] = asyncio.create_task(_finish(run_id))
        _tasks[run_id].add_done_callback(lambda _task: _tasks.pop(run_id, None))


async def _finish(run_id: str) -> None:
    try:
        run = await db.test_data.find_one({"_id": run_id})
        if run["state"] == "inserting":
            if utcnow() - run["insertingAt"] > INSERT_TIMEOUT:
                await _end(run_id, "failed", message="Inserting the rows was interrupted. Some of them may be in the tables.")
            return
        result = await _result(run)
        if result is None:
            return
        # Kept before anything else can go wrong; only one process inserts the rows.
        claimed = await db.test_data.update_one({"_id": run_id, "state": "running"}, {"$set": {
            "state": "inserting", "insertingAt": utcnow(), "producer": result["producer"], "usage": result["usage"], "plan": result["plan"], "generated": result["tables"]}})
        if claimed.modified_count:
            await _insert(run, result["tables"])
    except ApiError as error:
        # Dagu not answering for a moment does not end the run; the next look at it goes on.
        if error.status != 503:
            await _end(run_id, "failed", message=error.message)
    except Exception:
        logger.exception("Test data run %s failed.", run_id)
        await _end(run_id, "failed", message="The test data could not be created.")


async def _result(run: Document) -> Document | None:
    """Wait for the workflow; without a result the run is ended with the reason."""
    while True:
        raw = await dagu.find_run(WORKFLOW, run["_id"])
        age = utcnow() - run["startedAt"]
        details = evaluations._dag_run(raw) if raw else {}
        state = evaluations._state(details.get("statusLabel") or details.get("status")) if raw else "queued"
        if state == "succeeded":
            return (await dagu.get_run_artifact(WORKFLOW, run["_id"], path=f"{STEP}.json", capability=CAPABILITY))["result"]
        if state in ("failed", "cancelled"):
            log = (await dagu.get_step_log(WORKFLOW, run["_id"], STEP)).strip()
            await _end(run["_id"], "failed", message=log[-500:] or "The generation was stopped.")
            return None
        if age > TIMEOUT or (raw is None and age > database_generations.START_TIMEOUT):
            await _end(run["_id"], "failed", message="The generation did not finish.")
            return None
        await asyncio.sleep(2)


async def _insert(run: Document, tables: list[Document]) -> None:
    owner_id, generation_id = run["ownerId"], run["generationId"]
    if not await user_databases.active(owner_id, generation_id):
        await _end(run["_id"], "failed", message="The database was replaced in the meantime.")
        return
    inserted, rejected = {}, []
    columns = {table["name"]: [column["name"] for column in table["columns"]] for table in run["tables"]}
    # Referenced tables come first.
    for table in tables:
        name = table["name"]
        items = [{column: row[column] for column in columns[name]} for row in table["rows"]]
        errors = await user_databases.insert_generated(owner_id, generation_id, name, items)
        inserted[name] = len(items) - len(errors)
        rejected += [{"table": name, **error} for error in errors]
    await _end(run["_id"], "succeeded", inserted=inserted, rejected=rejected)


async def _end(run_id: str, state: str, **fields: object) -> None:
    await db.test_data.update_one({"_id": run_id, "state": {"$in": OPEN}}, {"$set": {"state": state, "finishedAt": utcnow(), **fields}})
