"""Fills the database of a person with rows that a language model wrote; for administrators only.

A run cannot be repeated exactly. MongoDB therefore keeps the request, the model, its plan and every row, including
those the database rejected: a realistic row that does not fit is a finding about the design, so nothing repairs it.
"""

import asyncio
import logging
from datetime import timedelta
from uuid import uuid4

from modeling_api.core.auth import User
from modeling_api.core.config import settings
from modeling_api.core.errors import ApiError
from modeling_api.db.client import db
from modeling_api.db.store import Document, to_api, utcnow
from modeling_api.schemas.database_generations import TestDataRequest
from modeling_api.services import ai_server, dagu, database_generations, design_checks, design_evidence, evaluations, guides, user_databases

logger = logging.getLogger(__name__)

WORKFLOW = "generate-test-data"
STEP = "generate_rows"
CAPABILITY = "test-data"
# A little longer than the workflow allows the service.
TIMEOUT = timedelta(minutes=20)
INSERT_TIMEOUT = timedelta(minutes=5)
OPEN = ("running", "inserting")


async def start(generation_id: str, body: TestDataRequest, user: User) -> Document:
    await database_generations.open_database(generation_id, user)
    current = await _latest(generation_id, user)
    if current and current["state"] in OPEN:
        raise ApiError(409, "TEST_DATA_RUNNING", "Test data is already being generated.")
    models = await ai_server.offered(settings.test_data_models)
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
    # What the tables alone make suspicious; whoever writes the rows decides whether it is ordinary in real life.
    situations = [item["situation"] for item in (await design_checks.start(generation_id, "structure", user))["findings"]] if body.limits != "none" else None
    encoded = guides.encode({"schema": "test-data-request/v2", "requestId": run_id, "today": now.date().isoformat(),
                             "seed": now.microsecond, "tables": tables, "existing": existing, "models": models, **request, "critical": situations, "many": body.limits == "many"})
    run = {"_id": run_id, "ownerId": user.id, "generationId": generation_id, "startedAt": now, "state": "running", "request": request,
           "tables": tables, "workflowVersion": await dagu.workflow_version(WORKFLOW)}
    await db.test_data.insert_one(run)
    try:
        await dagu.start_workflow(WORKFLOW, {"request": encoded}, run_id=run_id)
    except ApiError as error:
        await _end(run_id, "failed", message=error.message)
        raise
    _follow(run_id, user)
    return _view(run)


async def latest(generation_id: str, user: User) -> Document | None:
    """The newest run; after a reset of the database its rows are gone, and it no longer counts."""
    run = await _latest(generation_id, user)
    built = await user_databases.active(user.id, generation_id)
    if run is None or built is None or run["startedAt"] < built["builtAt"]:
        return None
    return _view(run)


async def _latest(generation_id: str, user: User) -> Document | None:
    run = await db.test_data.find_one({"generationId": generation_id, "ownerId": user.id}, sort=[("startedAt", -1)])
    if run and run["state"] in OPEN:
        # After a restart nobody follows the run any more.
        _follow(run["_id"], user)
    return run


def _view(run: Document) -> Document:
    fields = ("id", "startedAt", "finishedAt", "request", "message", "inserted", "rejected")
    view = {key: value for key, value in to_api(run).items() if key in fields}
    return {**view, "state": "running" if run["state"] in OPEN else run["state"], "model": (run.get("producer") or {}).get("model", {}).get("name")}


_tasks: dict[str, asyncio.Task] = {}


def _follow(run_id: str, user: User) -> None:
    if run_id not in _tasks:
        _tasks[run_id] = asyncio.create_task(_finish(run_id, user))
        _tasks[run_id].add_done_callback(lambda _task: _tasks.pop(run_id, None))


async def _finish(run_id: str, user: User) -> None:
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
            "state": "inserting", "insertingAt": utcnow(), "producer": result["producer"], "usage": result["usage"], "dropped": result["dropped"], "generated": result["tables"], "trials": result["trials"]}})
        if claimed.modified_count:
            await _insert(run, result["tables"], user)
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


async def _insert(run: Document, tables: list[Document], user: User) -> None:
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
    # Whoever sees the rows also finds the check that belongs to them.
    evidence_id = await design_evidence.create(generation_id, user, run["request"]["task"])
    await _end(run["_id"], "succeeded", inserted=inserted, rejected=rejected)
    design_evidence.follow(evidence_id, user)


async def _end(run_id: str, state: str, **fields: object) -> None:
    await db.test_data.update_one({"_id": run_id, "state": {"$in": OPEN}}, {"$set": {"state": state, "finishedAt": utcnow(), **fields}})
