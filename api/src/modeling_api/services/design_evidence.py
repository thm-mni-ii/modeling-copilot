"""Collects what goes wrong with a design into one list that a person can work through; for administrators only.

After every generation of test data, the design check looks at stored and refused rows and at the normal forms. Everything it
finds becomes a concrete statement with values of the database, and only what the database really cannot handle is kept.
A language model then words each entry as a question with what can be learned from it, all in one request. It decides nothing
but whether values that agree in a few rows only do so by accident.
"""

import asyncio
import logging
from collections import Counter
from datetime import timedelta
from uuid import uuid4

from modeling_api.core.auth import User
from modeling_api.core.config import settings
from modeling_api.core.errors import ApiError, not_found
from modeling_api.db.client import db
from modeling_api.db.store import Document, to_api, utcnow
from modeling_api.services import ai_server, dagu, database_generations, design_cases, design_checks, guides, user_databases

logger = logging.getLogger(__name__)

WORKFLOW = "word-design-evidence"
STEP = "word_evidence"
CAPABILITY = "design-evidence"
# The service answers within a minute or gives up. Without an answer, the plain texts are shown.
WORDING_TIMEOUT = timedelta(minutes=2)
# More would be too long for one lesson and for one question to the model.
MAX_ITEMS = 10
MAX_PER_KIND = 4
# What the rows showed comes before what was only put together from their values, and doubtful ones come last.
SEEN = ("rejected", "rows", "trial")


async def start(generation_id: str, user: User) -> Document:
    """Check again, for example after rows were added by hand."""
    await database_generations.open_database(generation_id, user)
    last = await _latest(generation_id, user)
    evidence_id = last["_id"] if last and last["state"] == "running" else await create(generation_id, user, last["task"] if last else "")
    follow(evidence_id, user)
    return _view(await db.design_evidence.find_one({"_id": evidence_id}))


async def create(generation_id: str, user: User, task: str) -> str:
    evidence_id = f"evidence-{uuid4()}"
    await db.design_evidence.insert_one({"_id": evidence_id, "ownerId": user.id, "generationId": generation_id, "startedAt": utcnow(), "state": "running", "task": task})
    return evidence_id


async def latest(generation_id: str, user: User) -> Document | None:
    """The newest list; after a reset of the database it no longer counts."""
    await database_generations._get(generation_id, user)
    evidence = await _latest(generation_id, user)
    built = await user_databases.active(user.id, generation_id)
    if evidence is None or built is None or evidence["startedAt"] < built["builtAt"]:
        return None
    if evidence["state"] == "running":
        follow(evidence["_id"], user)
    return _view(evidence)


async def _latest(generation_id: str, user: User) -> Document | None:
    return await db.design_evidence.find_one({"generationId": generation_id, "ownerId": user.id}, sort=[("startedAt", -1)])


async def run(evidence_id: str, item_id: str, user: User) -> Document:
    """Try an entry of the list in the database. Nothing of it remains, so it can be repeated and shown in any order."""
    database_generations._require_admin(user)
    evidence = await db.design_evidence.find_one({"_id": evidence_id, "ownerId": user.id})
    item = next((item for item in (evidence or {}).get("items", []) if item["id"] == item_id), None)
    if item is None:
        raise not_found()
    await database_generations.open_database(evidence["generationId"], user)
    tables = {table["name"]: table for table in await design_checks.current_tables(evidence["generationId"], user)}
    if item["case"]["table"] not in tables:
        raise ApiError(409, "TABLE_NOT_FOUND", "The table of this entry no longer exists. Check again.")
    results = await user_databases.attempt(user.id, evidence["generationId"], design_cases.statements(item["case"], tables), keep=False)
    holds, statement = design_cases.observe(item["case"], results)
    return {"holds": holds, "statement": statement or "The database gave another answer than before. The rows or tables have changed, so check again.",
            "results": [{key: result[key] for key in ("error", "rows", "rowCount")} for result in results]}


def _view(evidence: Document) -> Document:
    view = {key: value for key, value in to_api(evidence).items() if key in ("id", "startedAt", "state", "message", "normalForms", "coincidences", "wordedBy")}
    return {**view, "items": [{key: item[key] for key in ("id", "test", "table", "columns", "elementIds", "seen", "sql", "question", "learning", "violates")} | {"rows": item["case"]["stored"]} for item in evidence.get("items", [])]}


_tasks: dict[str, asyncio.Task] = {}


def follow(evidence_id: str, user: User) -> None:
    if evidence_id not in _tasks:
        _tasks[evidence_id] = asyncio.create_task(_collect(evidence_id, user))
        _tasks[evidence_id].add_done_callback(lambda _task: _tasks.pop(evidence_id, None))


async def _collect(evidence_id: str, user: User) -> None:
    try:
        evidence = await db.design_evidence.find_one({"_id": evidence_id})
        generation_id = evidence["generationId"]
        check = await design_checks.start(generation_id, "data", user)
        tables = await design_checks.current_tables(generation_id, user)
        database = design_cases.Database(tables, await design_checks.current_rows(user.id, tables))
        items = await _items(check, await _trials(evidence, user), database, generation_id, user)
        texts, wording = await _word(evidence, items, tables) if items else ({}, {})
        # Several entries can come from one finding, and what is an accident for one of them is so for all.
        findings = {item["findingId"] for item in items if item["findingId"] and texts.get(item["id"], {}).get("accident")}
        accidents = {item["id"] for item in items if item["findingId"] in findings or texts.get(item["id"], {}).get("accident")}
        shown = [item | {"question": texts.get(item["id"], {}).get("question") or f"{item['case']['event']} What happens?", "learning": texts.get(item["id"], {}).get("learning") or item["reason"]} for item in items]
        await _set(evidence_id, state="succeeded", checkId=check["id"], wording=wording, wordedBy=(wording.get("producer") or {}).get("model", {}).get("name") if texts else None,
                   normalForms=[{key: form[key] for key in ("table", "highest", "violations")} for form in check["normalForms"]],
                   items=[item for item in shown if item["id"] not in accidents], accidents=[item for item in shown if item["id"] in accidents], coincidences=len(accidents))
    except ApiError as error:
        await _set(evidence_id, state="failed", message=error.message)
    except Exception:
        logger.exception("Collecting the evidence %s failed.", evidence_id)
        await _set(evidence_id, state="failed", message="The design could not be checked.")


async def _set(evidence_id: str, **fields: object) -> None:
    await db.design_evidence.update_one({"_id": evidence_id, "state": "running"}, {"$set": {**fields, "finishedAt": utcnow()}})


async def _trials(evidence: Document, user: User) -> list[Document]:
    """What the language model would have liked to enter; kept with the rows it wrote since the last reset."""
    built = await user_databases.active(user.id, evidence["generationId"])
    runs = db.test_data.find({"generationId": evidence["generationId"], "ownerId": user.id, "state": {"$in": ["inserting", "succeeded"]}, "startedAt": {"$gt": built["builtAt"]}}, {"trials": 1}, sort=[("startedAt", -1)])
    return [trial for run in await runs.to_list() for trial in run.get("trials", [])]


async def _items(check: Document, trials: list[Document], database: design_cases.Database, generation_id: str, user: User) -> list[Document]:
    """Everything the database really cannot handle, most telling first."""
    found, statements, kinds = [], set(), Counter()
    ranked = sorted(design_cases.candidates(check["findings"], check["rejections"], trials, database), key=lambda entry: (entry[0]["doubt"] is not None, SEEN.index(entry[0]["seen"])))
    for shows, cases in ranked:
        if len(found) == MAX_ITEMS or kinds[shows["test"]] == MAX_PER_KIND:
            continue
        case, answer = await _first(cases, database, generation_id, user)
        if case is None:
            continue
        sql = [statement.as_string(None) for statement in design_cases.statements(case, database.tables)]
        if (key := "\n".join(sql)) in statements:
            continue
        statements.add(key)
        kinds[shows["test"]] += 1
        basis = shows["basis"] or {}
        found.append({**shows, "id": str(len(found) + 1), "table": case["table"], "case": case, "sql": sql, "answer": answer, "violates": basis.get("violates"),
                      "reason": basis.get("reason") or "The database refuses this row. Either the design is too narrow, or the row cannot occur in real life."})
    return found


async def _first(cases, database: design_cases.Database, generation_id: str, user: User) -> tuple[Document | None, str | None]:
    """The first case the design cannot handle, with what was seen. The database decides, and nothing of the trial remains."""
    for number, case in enumerate(cases):
        if number == design_cases.MAX_TRIES:
            break
        results = await user_databases.attempt(user.id, generation_id, design_cases.statements(case, database.tables), keep=False)
        holds, statement = design_cases.observe(case, results)
        if holds is False:
            return case, " ".join(filter(None, (statement, results[0]["error"])))
    return None, None


async def _word(evidence: Document, items: list[Document], tables: list[Document]) -> tuple[Document, Document]:
    """Question and learning by ID, and how they came about. Without a usable answer the plain texts remain."""
    overview = {table["label"] or table["name"]: list(dict.fromkeys(column["label"] for column in table["columns"] if not column["technical"])) for table in tables}
    run_id = f"designevidence-{uuid4()}"
    try:
        request = {"schema": "design-evidence-request/v1", "requestId": run_id, "seed": evidence["startedAt"].microsecond, "models": await ai_server.offered(settings.design_evidence_models),
                   "tables": overview, "task": evidence["task"],
                   "items": [{"id": item["id"], "test": item["test"], "event": item["case"]["event"], "answer": item["answer"], "reason": item["reason"], "violates": item["violates"], "doubt": item["doubt"]} for item in items]}
        await dagu.start_workflow(WORKFLOW, {"request": guides.encode(request)}, run_id=run_id)
        result = await database_generations.workflow_result(WORKFLOW, STEP, CAPABILITY, run_id, WORDING_TIMEOUT.total_seconds())
    except ApiError as error:
        logger.warning("The evidence %s was not worded: %s", evidence["_id"], error.message)
        return {}, {"runId": run_id, "problem": error.message}
    return result["texts"], {"runId": run_id, **{key: result[key] for key in ("producer", "usage", "refused")}}
