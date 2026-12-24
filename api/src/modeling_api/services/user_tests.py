"""Guides a person from their own model to a case that it cannot handle; for administrators only.

One round: tables from the model, everyday rows, both design checks, one confirmed finding as a task. The person predicts,
carries the case out, explains the result and revises the model. The next round tries the last case again first.
The rules find and verify the case, the language model only words it. MongoDB keeps every round with all answers.

Until the person has made a prediction, the API does not hand out the consequence. It never hands out rule or repair.
"""

import asyncio
import logging
from datetime import timedelta
from uuid import UUID, uuid4

from modeling_api.core.auth import User
from modeling_api.core.errors import ApiError, not_found
from modeling_api.db.client import db
from modeling_api.db.store import Document, to_api, utcnow
from modeling_api.schemas.database_generations import TestDataRequest, UserTestPrediction, UserTestStart
from modeling_api.services import dagu, database_generations, design_cases, design_checks, guides, test_data, user_databases

logger = logging.getLogger(__name__)

WORKFLOW = "pose-design-task"
STEP = "word_task"
CAPABILITY = "design-task"
# The case can be posed without the language model, so nobody has to wait longer for it.
WORDING_TIMEOUT = timedelta(minutes=7)
MAX_WISHES = 4_000
WISH = "If this happens in everyday life: "


async def start(model_id: UUID, body: UserTestStart, user: User) -> Document:
    """`continues` makes this the next round after the last case the person has seen the result of."""
    last = await _latest(model_id, user) if body.continues else None
    previous = last and (last if last.get("outcome") else await db.user_tests.find_one({"_id": last.get("previousId")}))
    generation = await database_generations.start(model_id, user)
    test = {"_id": f"usertest-{uuid4()}", "ownerId": user.id, "modelId": str(model_id), "generationId": generation["id"], "startedAt": utcnow(),
            "phase": "structure", "task": body.task, "previousId": previous["_id"] if previous else None, "round": previous["round"] + 1 if previous else 1}
    await db.user_tests.insert_one(test)
    return _view(test)


async def latest(model_id: UUID, user: User) -> Document | None:
    test = await _latest(model_id, user)
    return await detail(test["_id"], user) if test else None


async def _latest(model_id: UUID, user: User) -> Document | None:
    database_generations._require_admin(user)
    return await db.user_tests.find_one({"modelId": str(model_id), "ownerId": user.id}, sort=[("startedAt", -1)])


async def detail(test_id: str, user: User) -> Document:
    test = await _get(test_id, user)
    if test["phase"] == "preparing":
        # After a restart nobody works on it any more.
        _follow(test_id, user)
    return _view(test)


async def _get(test_id: str, user: User) -> Document:
    database_generations._require_admin(user)
    test = await db.user_tests.find_one({"_id": test_id, "ownerId": user.id})
    if test is None:
        raise not_found()
    return test


async def _move(test: Document, phases: tuple[str, ...], fields: Document) -> Document:
    """Go on from one of these phases; two open tabs cannot answer twice."""
    if not (await db.user_tests.update_one({"_id": test["_id"], "phase": {"$in": phases}}, {"$set": fields})).matched_count:
        raise ApiError(409, "USER_TEST_MOVED_ON", "This step is already done. Reload the page to see the current one.")
    return _view(await db.user_tests.find_one({"_id": test["_id"]}))


async def prepare(test_id: str, user: User) -> Document:
    """Fill and check the database as soon as the person has confirmed the schema; also tries again after an error."""
    test = await _get(test_id, user)
    await database_generations.open_database(test["generationId"], user)
    view = await _move(test, ("structure", "failed"), {"phase": "preparing", "stage": "structure", "message": None})
    _follow(test_id, user)
    return view


async def predict(test_id: str, body: UserTestPrediction, user: User) -> Document:
    prediction = {**body.model_dump(by_alias=True), "at": utcnow()}
    return await _move(await _get(test_id, user), ("predict",), {"phase": "try", "prediction": prediction})


async def carry_out(test_id: str, user: User) -> Document:
    """The person's own change: it stays in the database and in its log, whether the database accepts it or not."""
    test = await _get(test_id, user)
    if test["phase"] != "try":
        raise ApiError(409, "USER_TEST_MOVED_ON", "This step is already done. Reload the page to see the current one.")
    generation_id, case = test["generationId"], test["case"]
    await database_generations.open_database(generation_id, user)
    table = next((table for table in await design_checks.current_tables(generation_id, user) if table["name"] == case["table"]), None)
    if table is None:
        raise ApiError(409, "TABLE_NOT_FOUND", "The table of this case no longer exists. Start again.")
    results = await user_databases.attempt(user.id, generation_id, design_cases.statements(case, table), keep=True)
    statement = design_cases.consequence(case, results)
    outcome = {"at": utcnow(), "occurred": statement is not None, "answer": results[0]["error"], "rowCount": results[0]["rowCount"],
               "statement": statement or "This time the case caused no problem. The rows or tables have changed since it was checked.",
               "rows": results[-1]["rows"] if case["kind"] == "update" else [] if case["kind"] == "delete" else case["stored"]}
    return await _move(test, ("try",), {"phase": "explain", "outcome": outcome})


async def explain(test_id: str, text: str, user: User) -> Document:
    return await _move(await _get(test_id, user), ("explain",), {"phase": "revise", "explanation": {"text": text, "at": utcnow()}})


def _view(test: Document) -> Document:
    phase, case, prediction, outcome = test["phase"], test.get("case"), test.get("prediction"), test.get("outcome")
    view = {key: value for key, value in to_api(test).items() if key in ("id", "generationId", "startedAt", "round", "phase", "stage", "message", "data", "retest", "notObserved")}
    # Polling goes on only while the server works.
    view["state"] = {"preparing": "running", "failed": "failed", "clear": "succeeded"}.get(phase, "waiting")
    if case:
        texts = test["texts"]
        view["task"] = {"table": case["table"], "kind": case["kind"], "situation": texts["situation"], "question": texts["question"], "wordedBy": texts["wordedBy"],
                        "entry": case.get("entry"), "fields": case["fields"]}
    if prediction:
        view["prediction"] = {key: prediction[key] for key in ("expectation", "text")}
    if outcome:
        view["outcome"] = {**{key: outcome[key] for key in ("occurred", "statement", "answer", "rowCount")}, "reflection": test["texts"]["reflection"] if outcome["occurred"] else "What was different this time? Look at what you changed in the database before.",
                           "table": case["table"], "columns": case["columns"], "rows": outcome["rows"], "elementIds": case["elementIds"]}
    if test.get("explanation"):
        view["explanation"] = test["explanation"]["text"]
    return view


_tasks: dict[str, asyncio.Task] = {}


def _follow(test_id: str, user: User) -> None:
    if test_id not in _tasks:
        _tasks[test_id] = asyncio.create_task(_prepare(test_id, user))
        _tasks[test_id].add_done_callback(lambda _task: _tasks.pop(test_id, None))


async def _set(test_id: str, **fields: object) -> None:
    await db.user_tests.update_one({"_id": test_id, "phase": "preparing"}, {"$set": fields})


async def _prepare(test_id: str, user: User) -> None:
    """Every part can run again, so that an interrupted round goes on; only the rows are never generated twice."""
    try:
        test = await db.user_tests.find_one({"_id": test_id})
        previous = await db.user_tests.find_one({"_id": test["previousId"]}) if test["previousId"] else None
        generation_id = test["generationId"]
        structure = await design_checks.start(generation_id, "structure", user)
        await _set(test_id, stage="data")
        run = await _fill(test, structure["findings"], previous, user)
        await _set(test_id, stage="check", data={"model": run["producer"]["model"]["name"], "rowCount": sum(run["inserted"].values())})
        check = await design_checks.start(generation_id, "data", user)
        tables = await design_checks.current_tables(generation_id, user)
        database = design_cases.Database(tables, await design_checks.current_rows(user.id, tables))
        found: Document = {"checkIds": [structure["id"], check["id"]], "notObserved": sum(item["status"] == "not_observed" for item in check["findings"])}
        if previous:
            found["retest"] = await _retest(previous["case"], check["findings"], database, generation_id, user)
        case = await _choose_case(check, database, generation_id, user)
        if case is None:
            await _set(test_id, phase="clear", **found)
            return
        await _set(test_id, stage="task", **found)
        texts = await _word(test, case, run["request"]["model"])
        await _set(test_id, phase="predict", case=case, texts=texts)
    except ApiError as error:
        await _set(test_id, phase="failed", message=error.message)
    except Exception:
        logger.exception("Preparing the user test %s failed.", test_id)
        await _set(test_id, phase="failed", message="The case could not be prepared.")


async def _fill(test: Document, findings: list[Document], previous: Document | None, user: User) -> Document:
    """Rows from the first model that answers: one of the AI server, or else the local one."""
    offered = (await test_data.models())["models"][:1]
    wishes, situations = "", [*([previous["case"].get("wish") or previous["case"]["event"]] if previous else []), *(item["situation"] for item in findings)]
    for situation in situations:
        if len(wishes) + len(WISH) + len(situation) < MAX_WISHES:
            wishes += f"{WISH}{situation}\n"
    run_id, run = test.get("testDataId"), None
    for model in [*([] if run_id is None else [""]), *offered, None]:
        if model != "":
            body = TestDataRequest(wishes=wishes.strip(), task=test["task"], model=model)
            run_id = (await test_data.start(test["generationId"], body, user))["id"]
            await _set(test["_id"], testDataId=run_id)
        while True:
            await test_data.latest(test["generationId"], user)
            run = await db.test_data.find_one({"_id": run_id})
            if run["state"] not in test_data.OPEN:
                break
            await asyncio.sleep(2)
        if run["state"] == "succeeded":
            return run
    raise ApiError(502, "TEST_DATA_FAILED", run["message"] or "The rows could not be generated.")


async def _choose_case(check: Document, database: design_cases.Database, generation_id: str, user: User) -> Document | None:
    """The first confirmed finding whose consequence occurs with concrete values. The database decides, and nothing of the trial remains."""
    for finding in check["findings"]:
        if finding["status"] != "confirmed":
            continue
        for case in design_cases.build(finding, check["rejections"], database):
            results = await user_databases.attempt(user.id, generation_id, design_cases.statements(case, database.tables[case["table"]]), keep=False)
            if design_cases.consequence(case, results):
                return case
    return None


async def _retest(case: Document, findings: list[Document], database: design_cases.Database, generation_id: str, user: User) -> Document:
    """What became of the last case. Entries can be tried again; everything else is told from the new findings."""
    places = set(case["elementIds"][1:])
    same = [item for item in findings if item["test"] == case["test"] and (places & set(item["elementIds"][1:]) or item["elementIds"] == case["elementIds"])]
    if copy := design_cases.replay(case, database, bool(same)):
        table, entries = copy
        results = await user_databases.attempt(user.id, generation_id, [user_databases.insert_statement(table, entry) for entry in entries], keep=False)
        if len(results) == len(entries):
            if not results or results[-1]["error"] is None:
                return {"status": "solved", "event": case["event"], "statement": "Your last case was tried again. The database accepts it now."}
            if results[-1]["code"] in design_cases.REFUSED[case["test"]]:
                return {"status": "open", "event": case["event"], "statement": "Your last case was tried again. The database still does not accept it."}
    if any(item["status"] == "confirmed" for item in same):
        return {"status": "open", "event": case["event"], "statement": "What happened in your last case still happens in the new tables."}
    if same:
        return {"status": "unclear", "event": case["event"], "statement": "The new rows do not show what happened in your last case. That does not mean that it cannot happen any more."}
    return {"status": "solved", "event": case["event"], "statement": "What happened in your last case no longer shows up in the new tables."}


async def _word(test: Document, case: Document, model: str | None) -> Document:
    """The texts of the task. Without usable ones from the language model, the plain texts of the case are good enough."""
    plain = {"situation": case["event"], "question": case["question"], "reflection": case["reflection"], "wordedBy": None}
    run_id = f"designtask-{uuid4()}"
    request = {"schema": "design-task-request/v1", "requestId": run_id, "seed": test["startedAt"].microsecond, "model": model, "task": test["task"],
               "case": {key: case[key] for key in ("kind", "tableLabel", "event", "background", "question", "reflection", "mentions")}}
    try:
        await dagu.start_workflow(WORKFLOW, {"request": guides.encode(request)}, run_id=run_id)
        result = await database_generations.workflow_result(WORKFLOW, STEP, CAPABILITY, run_id, WORDING_TIMEOUT.total_seconds())
    except ApiError as error:
        logger.warning("The case %s was not worded: %s", run_id, error.message)
        return plain | {"runId": run_id, "problem": error.message}
    kept = {"runId": run_id, "producer": result["producer"], "usage": result["usage"], "attempts": result["attempts"]}
    return (plain | result["texts"] | {"wordedBy": result["producer"]["model"]["name"]} if result["texts"] else plain) | kept
