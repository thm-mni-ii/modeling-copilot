"""Derives a relational schema and SQL from a saved model through Dagu; for administrators only.

A person confirms the schema in between. The two parts are separate runs, because a waiting Dagu run
never ends by itself and would keep its workspace.

MongoDB keeps everything a run produced: model, results of the steps, confirmed schema and SQL. These documents
stay even if the model is deleted. Dagu only holds a run until its results are copied. A model that has not
changed is not analysed again; to change a confirmed schema, a person starts a new run.
"""

import asyncio
import json
import logging
from asyncio import gather
from datetime import datetime, timedelta
from hashlib import sha256
from typing import get_args
from uuid import UUID, uuid4

from modeling_api.core.auth import User
from modeling_api.core.errors import ApiError, not_found
from modeling_api.db.client import db
from modeling_api.db.store import Document, to_api, utcnow
from modeling_api.schemas.database_generations import ColumnType, SchemaReview
from modeling_api.services import dagu, evaluations, guides, models, user_databases

logger = logging.getLogger(__name__)

WORKFLOW = "model-to-database"
SQL_WORKFLOW = "relational-schema-to-sql"
# hist_retention_days of the workflows; afterwards there is nothing left to copy.
RETENTION = timedelta(days=7)
COLLECT_SECONDS = 3600
FINISHED = ("succeeded", "failed", "cancelled")
# A run that Dagu does not know by then was never started.
START_TIMEOUT = timedelta(minutes=2)
# Step name in the workflow (its artifact is <name>.json), label, capability of the service result.
STEPS = (
    ("prepare_input", "Model snapshot", "workflow-input"),
    ("parse_model", "Diagram graph", "graph-parser"),
    ("map_schema", "Relational schema", "relational-schema"),
    ("suggest_types", "Column types", "type-suggestion"),
)
SQL_STEP = ("render_sql", "SQL", "relational-schema")
# Waiting for the SQL run and building the database together stay well below this.
BUILD_TIMEOUT = timedelta(minutes=5)
# Suggested for a decimal number: euro amounts and most measurements fit.
DECIMAL = {"precision": 10, "scale": 2}


def _require_admin(user: User) -> None:
    if not user.is_admin:
        raise ApiError(403, "FORBIDDEN", "Database generation requires administrator access.")


async def start(model_id: UUID, user: User) -> Document:
    _require_admin(user)
    model = await models.get_model(model_id, user)
    version_id = model.get("latestVersionId")
    if not version_id:
        raise ApiError(409, "SUBMISSION_NOT_SAVED", "Save the model before generating a database.")
    version = await models.get_version(model_id, UUID(version_id), user)
    submission = {"modelId": str(model_id), "versionId": version_id}
    generation_id, now = f"database-{uuid4()}", utcnow()
    # The shared input contract needs a task; this one only declares that no sample solution exists.
    task = {"taskId": str(model_id), "versionId": version_id, "workspaceLanguages": [], "data": {"sampleSolutions": []}}
    bundle, _descriptors = await evaluations._evaluation_input(
        generation_id, task, {**submission, "data": version["data"], "workspaceLanguages": version["workspaceLanguages"]},
        [], require_references=False)
    encoded = guides.encode(bundle)
    workflow_version = await dagu.workflow_version(WORKFLOW)
    model_hash = _hash([bundle["models"][0]["snapshot"]["data"], bundle["models"][0]["snapshot"]["workspaceLanguages"], bundle["languages"]])
    generation = {"_id": generation_id, "ownerId": user.id, "modelId": str(model_id), "submission": submission, "startedAt": now,
                  "workflowVersion": workflow_version, "modelHash": model_hash,
                  "model": {"data": version["data"], "workspaceLanguages": version["workspaceLanguages"]}}
    # Only own runs: their results name the model they came from.
    earlier = workflow_version and await db.database_generations.find_one(
        {"ownerId": user.id, "modelHash": model_hash, "workflowVersion": workflow_version, "analysis.state": "succeeded"},
        sort=[("startedAt", -1)])
    if earlier and _is_complete(earlier["analysis"]):
        generation |= {"analysis": earlier["analysis"], "reusedFrom": earlier["analysis"]["finishedAt"]}
        await db.database_generations.insert_one(generation)
        return await _inspect(generation)
    await db.database_generations.insert_one(generation)
    await dagu.start_workflow(WORKFLOW, {"evaluation_id": generation_id, "evaluation_input": encoded}, run_id=generation_id)
    return _view(generation, "queued", _open_steps())


def _hash(value: object) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _is_complete(analysis: Document) -> bool:
    """Without an answer of the language model the types are only defaults; the next run should ask again."""
    return all(column["confidence"] is not None for column in analysis["steps"][3]["result"]["columns"])


async def latest(model_id: UUID, user: User) -> Document | None:
    _require_admin(user)
    generation = await db.database_generations.find_one(
        {"modelId": str(model_id), "ownerId": user.id}, sort=[("startedAt", -1)])
    return await _inspect(generation) if generation else None


async def detail(generation_id: str, user: User) -> Document:
    return await _inspect(await _get(generation_id, user))


async def _get(generation_id: str, user: User) -> Document:
    _require_admin(user)
    generation = await db.database_generations.find_one({"_id": generation_id, "ownerId": user.id})
    if generation is None:
        raise not_found()
    return generation


async def draft(generation_id: str, user: User) -> Document:
    """The confirmed schema if there is one, else the proposal with the changes made to earlier runs of the model."""
    generation = await _get(generation_id, user)
    _schema, tables = _proposal(await _analysis(generation))
    earlier = generation if generation.get("review") else await db.database_generations.find_one(
        {"modelId": generation["modelId"], "ownerId": user.id, "review": {"$exists": True}}, sort=[("startedAt", -1)])
    if earlier:
        _keep_changes(tables, earlier["review"])
    return {"tables": tables}


async def confirm(generation_id: str, body: SchemaReview, user: User) -> Document:
    generation = await _get(generation_id, user)
    previous = generation.get("review")
    if previous and (await _sql_result(generation))["state"] not in ("failed", "cancelled"):
        raise ApiError(409, "REVIEW_CLOSED", "This schema is already confirmed. Start a new run to change it.")
    schema, proposal = _proposal(await _analysis(generation))
    tables = body.model_dump(mode="json", by_alias=True)["tables"]
    if _names(tables) != _names(proposal):
        raise ApiError(409, "REVIEW_OUTDATED", "The confirmed schema does not belong to this run.")
    encoded = guides.encode({"schemaVersion": 1, "schema": "workflow-result/v1", "status": "ok", "capability": "relational-schema",
                             "result": schema, "review": tables})
    review = {"runId": f"{generation_id}-{uuid4().hex[:8]}", "confirmedAt": utcnow(), "tables": tables, "proposal": proposal}
    # Two open tabs must not confirm the same run twice.
    unchanged = {"review.runId": previous["runId"]} if previous else {"review": {"$exists": False}}
    if not (await db.database_generations.update_one({"_id": generation_id, **unchanged}, {"$set": {"review": review, "database": {"state": "queued", "at": utcnow()}}})).matched_count:
        raise ApiError(409, "REVIEW_CLOSED", "This schema was confirmed in the meantime.")
    try:
        await dagu.start_workflow(SQL_WORKFLOW, {"reviewed_schema": encoded}, run_id=review["runId"])
    except ApiError:
        await db.database_generations.update_one({"_id": generation_id, "review.runId": review["runId"]}, {"$unset": {"review": "", "database": ""}})
        raise
    task = asyncio.create_task(_build_after_sql(generation_id))
    _builds.add(task)
    task.add_done_callback(_builds.discard)
    return await detail(generation_id, user)


# asyncio only keeps weak references to running tasks.
_builds: set[asyncio.Task] = set()


async def _build_after_sql(generation_id: str) -> None:
    """After a restart in between, the person can create the database with a click."""
    try:
        while True:
            generation = await db.database_generations.find_one({"_id": generation_id})
            result = await _sql_result(generation)
            if result["state"] in FINISHED or utcnow() - generation["database"]["at"] > BUILD_TIMEOUT:
                break
            await asyncio.sleep(1)
        newest = await db.database_generations.find_one({"ownerId": generation["ownerId"], "review": {"$exists": True}}, sort=[("review.confirmedAt", -1)])
        if result["state"] == "succeeded" and newest["_id"] == generation_id:
            await _build(generation, result, "model")
    except Exception:
        logger.exception("Building the database of %s failed.", generation_id)
        await _set_database(generation_id, "failed", "The database could not be created.")


async def _build(generation: Document, sql_result: Document, source: str) -> None:
    try:
        await user_databases.build(generation["ownerId"], generation["_id"], sql_result["steps"][0]["result"]["sql"]["postgresql"], source)
    except ApiError as error:
        await _set_database(generation["_id"], "failed", error.message)
    else:
        await _set_database(generation["_id"], "succeeded")


async def _set_database(generation_id: str, state: str, message: str | None = None) -> None:
    await db.database_generations.update_one({"_id": generation_id}, {"$set": {"database": {"state": state, "message": message, "at": utcnow()}}})


async def _finished_sql(generation: Document) -> Document:
    result = await _sql_result(generation) if generation.get("review") else None
    if result is None or result["state"] != "succeeded" or result["steps"][0]["result"] is None:
        raise ApiError(409, "SQL_NOT_READY", "This run has no SQL yet.")
    return result


async def create_database(generation_id: str, user: User) -> Document:
    generation = await _get(generation_id, user)
    await _build(generation, await _finished_sql(generation), "reset")
    return await detail(generation_id, user)


async def open_database(generation_id: str, user: User) -> None:
    """Require that the database of the person still belongs to this run."""
    await _get(generation_id, user)
    if not await user_databases.active(user.id, generation_id):
        raise ApiError(409, "DATABASE_REPLACED", "This database no longer exists. Create it again.")


def _names(tables: list[Document]) -> list[tuple[str, list[str]]]:
    return sorted((table["name"], sorted(column["name"] for column in table["columns"])) for table in tables)


def _proposal(analysis: Document) -> tuple[Document, list[Document]]:
    """Derived schema and its editable form; columns without a suggestion become varchar and have to be checked."""
    schema, types = (step["result"] for step in analysis["steps"][2:4])
    if schema is None:
        raise ApiError(409, "SCHEMA_NOT_READY", "The relational schema of this run is not available.")
    if any("typeSource" not in column or column["type"] not in get_args(ColumnType) for table in schema["tables"] for column in table["columns"]):
        raise ApiError(409, "SCHEMA_OUTDATED", "This run is older than the schema review. Please start a new one.")
    suggested = {(item["table"], item["column"]): item for item in types["columns"]} if types else {}
    tables = []
    for table in schema["tables"]:
        columns = []
        for column in table["columns"]:
            is_open = column["typeSource"] == "open"
            suggestion = suggested.get((table["name"], column["name"]), {"type": "varchar", "length": 255, "check": True}) if is_open else column
            details = DECIMAL if is_open and suggestion["type"] == "decimal" else suggestion
            columns.append({
                "name": column["name"], "newName": column["name"], "label": column["label"], "elementId": column["elementId"],
                "type": suggestion["type"], "length": suggestion.get("length"), "precision": details.get("precision"), "scale": details.get("scale"),
                "nullable": column["nullable"], "key": column["name"] in table["primaryKey"],
                "typeSource": "suggested" if is_open else column["typeSource"], "check": is_open and suggestion["check"]})
        tables.append({"name": table["name"], "newName": table["name"], "label": table["label"], "elementId": table["elementId"], "columns": columns})
    return schema, tables


def _keep_changes(tables: list[Document], review: Document) -> None:
    """Carry over what a person changed, as long as the diagram still says the same about that element."""
    def identity(item: Document) -> tuple[str, str]:
        return item["elementId"], item["label"]

    def carry(item: Document, before: Document, confirmed: Document, fields: tuple[str, ...], always: bool = False) -> bool:
        changed = any(confirmed[field] != before[field] for field in fields)
        if changed and (always or all(item[field] == before[field] for field in fields)):
            item.update({field: confirmed[field] for field in fields})
            return True
        return False

    confirmed_tables = {table["name"]: table for table in review["tables"]}
    earlier = {identity(table): table for table in review["proposal"]}
    for table in tables:
        before = earlier.get(identity(table))
        if before is None:
            continue
        confirmed = confirmed_tables[before["name"]]
        carry(table, before, confirmed, ("newName",))
        confirmed_columns = {column["name"]: column for column in confirmed["columns"]}
        columns_before = {identity(column): column for column in before["columns"]}
        for column in table["columns"]:
            old = columns_before.get(identity(column))
            if old is None:
                continue
            new = confirmed_columns[old["name"]]
            for field in ("newName", "nullable", "key"):
                carry(column, old, new, (field,))
            suggested = column["typeSource"] == "suggested"
            carry(column, old, new, ("type", "length", "precision", "scale"), always=suggested)
            # A person has already confirmed this type, whether changed or not.
            if suggested and column["type"] == new["type"]:
                column["check"] = False


def _view(generation: Document, state: str, steps: list[Document]) -> Document:
    return {**{key: value for key, value in to_api(generation).items() if key in ("id", "submission", "startedAt", "reusedFrom")},
            "state": state, "steps": steps}


def _open_steps() -> list[Document]:
    return [*(_step(*step[:2]) for step in STEPS), _step("review", "Your review"), _step(*SQL_STEP[:2]), _step("database", "Database"), _step("test_data", "Test data")]


async def _test_data(generation: Document) -> Document:
    """Optional, so it does not change the state of the generation."""
    run = await db.test_data.find_one({"generationId": generation["_id"]}, sort=[("startedAt", -1)])
    if run is None:
        return _step("test_data", "Test data", summary="Optional: generate it in the database view.")
    if run["state"] == "succeeded":
        return _step("test_data", "Test data", "succeeded", f"{sum(run['inserted'].values())} rows added, {len(run['rejected'])} rejected by the database.")
    return _step("test_data", "Test data", "failed" if run["state"] == "failed" else "running", run.get("message"))


def _step(name: str, label: str, status: str = "pending", summary: str | None = None, result: Document | None = None) -> Document:
    return {"id": name, "label": label, "status": status, "resultSummary": summary, "result": result}


async def _inspect(generation: Document) -> Document:
    analysis = await _analysis(generation)
    state, steps = analysis["state"], analysis["steps"]
    review, sql, database = _step("review", "Your review"), _step(*SQL_STEP[:2]), _step("database", "Database")
    if confirmed := generation.get("review"):
        review = _step("review", "Your review", "succeeded", f"Confirmed for {len(confirmed['tables'])} tables.")
        result = await _sql_result(generation)
        state, [sql] = result["state"], result["steps"]
        if state == "succeeded":
            state, database = await _inspect_database(generation)
    elif state in FINISHED and steps[2]["status"] == "succeeded":
        # A person can also go on without suggested types.
        state = "waiting"
        review = _step("review", "Your review", "waiting", "Check names, types and keys, then confirm to create the SQL.")
    return _view(generation, state, [*steps, review, sql, database, await _test_data(generation)])


async def _inspect_database(generation: Document) -> tuple[str, Document]:
    if current := await user_databases.active(generation["ownerId"], generation["_id"]):
        return "succeeded", _step("database", "Database", "succeeded", "The database is ready.", {
            "schema": "user-database/v1", "builtAt": current["builtAt"].isoformat(), "expiresAt": current["expiresAt"].isoformat()})
    build = generation.get("database") or {}
    if build.get("state") == "queued" and utcnow() - build["at"] < BUILD_TIMEOUT:
        return "running", _step("database", "Database", "running")
    if build.get("state") == "failed":
        return "failed", _step("database", "Database", "failed", build["message"])
    return "succeeded", _step("database", "Database", summary="There is no database for this run now. It can be created again from the stored SQL.")


async def _analysis(generation: Document) -> Document:
    """State and steps up to the suggested types."""
    return generation.get("analysis") or await _collect(
        generation, "analysis", WORKFLOW, generation["_id"], generation["startedAt"], STEPS)


async def _sql_result(generation: Document) -> Document:
    review = generation["review"]
    return review.get("sql") or await _collect(
        generation, "review.sql", SQL_WORKFLOW, review["runId"], review["confirmedAt"], (SQL_STEP,))


async def _collect(generation: Document, field: str, workflow: str, run_id: str, started_at: datetime, steps: tuple[tuple[str, str, str], ...]) -> Document:
    """Read a run from Dagu and keep its results as soon as it has ended."""
    raw = await dagu.find_run(workflow, run_id)
    if raw is None:
        late = utcnow() - started_at > START_TIMEOUT
        return {"state": "failed" if late else "queued", "steps": [_step(*step[:2]) for step in steps]}
    run = evaluations._dag_run(raw)
    result = {"state": evaluations._state(run.get("statusLabel") or run.get("status")),
              "steps": await _inspect_steps(workflow, run_id, run, steps)}
    # A result that could not be read just now is not final.
    if result["state"] in FINISHED and all(step["result"] is not None for step in result["steps"] if step["status"] == "succeeded"):
        result["finishedAt"] = utcnow()
        same_run = {"review.runId": run_id} if field == "review.sql" else {}
        await db.database_generations.update_one({"_id": generation["_id"], field: {"$exists": False}, **same_run}, {"$set": {field: result}})
    return result


async def workflow_result(workflow: str, step: str, capability: str, run_id: str, seconds: float) -> Document:
    """Wait for a workflow with a single step and return its result."""
    deadline = asyncio.get_running_loop().time() + seconds
    while asyncio.get_running_loop().time() < deadline:
        raw = await dagu.find_run(workflow, run_id)
        details = evaluations._dag_run(raw) if raw else {}
        state = evaluations._state(details.get("statusLabel") or details.get("status")) if raw else "queued"
        if state == "succeeded":
            return (await dagu.get_run_artifact(workflow, run_id, path=f"{step}.json", capability=capability))["result"]
        if state in ("failed", "cancelled"):
            log = (await dagu.get_step_log(workflow, run_id, step)).strip()
            raise ApiError(502, "WORKFLOW_FAILED", log[-500:] or "The workflow was stopped.")
        await asyncio.sleep(0.5)
    raise ApiError(504, "WORKFLOW_TIMEOUT", "The workflow did not finish in time. Please try again.")


async def _collect_open() -> None:
    """Keep the results of runs that nobody opened after they ended."""
    query = {"startedAt": {"$gt": utcnow() - RETENTION - timedelta(days=1)},
             "$or": [{"analysis": {"$exists": False}}, {"review": {"$exists": True}, "review.sql": {"$exists": False}}]}
    async for generation in db.database_generations.find(query):
        await _inspect(generation)


_collector: asyncio.Task | None = None


async def _collect_regularly() -> None:
    while True:
        try:
            await _collect_open()
        except Exception:
            logger.warning("Keeping the results of database generations failed.", exc_info=True)
        try:
            await user_databases.clean_up()
        except Exception:
            logger.warning("Cleaning up the databases failed.", exc_info=True)
        await asyncio.sleep(COLLECT_SECONDS)


def ensure_collecting() -> None:
    global _collector
    if _collector is None or _collector.done():
        _collector = asyncio.get_running_loop().create_task(_collect_regularly())


async def stop_collecting() -> None:
    if _collector is not None:
        _collector.cancel()
        await gather(_collector, return_exceptions=True)


async def _inspect_steps(workflow: str, run_id: str, run: Document, steps: tuple[tuple[str, str, str], ...]) -> list[Document]:
    nodes = {(node.get("step") or {}).get("name") or node.get("name"): node for node in run.get("nodes", [])}
    return list(await gather(*(_inspect_step(workflow, run_id, nodes.get(step[0], {}), *step) for step in steps)))


async def _inspect_step(workflow: str, run_id: str, node: Document, name: str, label: str, capability: str) -> Document:
    status = evaluations._state(node.get("statusLabel") or node.get("status") or "pending")
    try:
        if status == "succeeded":
            output = await dagu.get_run_artifact(workflow, run_id, path=f"{name}.json", capability=capability)
            return _step(name, label, status, output.get("summary"), output["result"])
        if status == "failed":
            # The service explains a rejected input in its response body, which Dagu keeps as the step output.
            log = await dagu.get_step_log(workflow, run_id, name)
            return _step(name, label, status, "\n".join(filter(None, [log.strip(), node.get("error")])) or None)
    except ApiError as error:
        return _step(name, label, status, error.message)
    return _step(name, label, status)
