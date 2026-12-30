"""The pirate's guided steps: learner view, Dagu checks and personal progress."""

import base64
import gzip
import json
from collections import Counter
from datetime import timedelta
from uuid import UUID, uuid4, uuid5

from modeling_api.core.errors import ApiError, conflict, not_found
from modeling_api.db.client import db
from modeling_api.db.store import utcnow
from modeling_api.schemas.guides import GuideCheckState, GuideContext, parse_reference
from modeling_api.services import dagu, evaluations, models, task_variants, tasks
from modeling_api.services.learning_path_store import update_step_state
from modeling_api.services.learning_paths import get_model_context, step_context

WORKFLOW = "pirate-guide"
CHECK_LIFETIME = timedelta(hours=1)
# A run that Dagu does not report as finished by then will not answer the learner any more.
CHECK_TIMEOUT = timedelta(minutes=2)
HIDDEN_ISSUE = "hidden"
HIDDEN_TEXT = "Im Modell steckt noch mindestens ein Fehler."


async def guided_variant(model):
    """(variant, release) of a model; variant is None unless it leads through steps."""
    reference = model["taskVersion"]
    release = await db.task_version.find_one({"_id": reference["versionId"], "taskId": reference["taskId"]})
    variant = task_variants.find(release["data"], model.get("taskVariantId")) if release else None
    return (variant if variant and variant.steps else None), release


def is_done(state, step_id):
    return bool(state.get("guide", {}).get(step_id, {}).get("doneAt"))


def is_complete(guide, state):
    return all(is_done(state, step.id) for step in guide.steps)


def context(guide, state):
    types = {cell.get("id"): cell.get("connectionId") or cell.get("diagramElementType")
             for cell in parse_reference(guide.reference_xml).iter("Cell")}
    return GuideContext.model_validate({"completed": is_complete(guide, state), "steps": [{
        **step.model_dump(include={"id", "html", "tone", "hint", "success", "validation", "trigger", "button", "feedback"}),
        # Counts would tell how much is still wrong.
        "required": Counter(types[cell.cell_id] for cell in step.cells) if step.feedback == "full" else {},
        "minChanges": task_variants.open_changes(guide, step) if step.trigger == "auto" and step.feedback == "full" else 0,
        "done": is_done(state, step.id),
        "hintShown": bool(state.get("guide", {}).get(step.id, {}).get("hintAt")),
    } for step in guide.steps]})


def encode(bundle):
    encoded = base64.b64encode(gzip.compress(json.dumps(
        bundle, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(), mtime=0)).decode("ascii")
    if len(encoded) > 100_000:
        raise ApiError(422, "EVALUATION_INPUT_TOO_LARGE", "The complete evaluation snapshot exceeds the workflow launch limit.")
    return encoded


async def check_input(check_id, reference, release, guide, step, submission, previous_issues):
    """The regular evaluation input with the step's partial model as its only reference."""
    languages = release["workspaceLanguages"]

    def snapshot(source, xml):
        return {"modelId": source["modelId"], "versionId": source["versionId"], "workspaceLanguages": languages,
                "data": {"format": "maxgraph-xml", "version": 1, "name": source["name"], "xml": xml}}

    solution = {f"{part}Id": str(uuid5(UUID(release["_id"]), f"guide:{step.id}:{part}")) for part in ("model", "version")}
    task = {**reference, "workspaceLanguages": languages, "data": {
        **{key: value for key, value in release["data"].items() if key not in ("variants", "contentDocument")},
        "sampleSolutions": [solution],
    }}
    bundle, _descriptors = await evaluations._evaluation_input(
        check_id, task, snapshot(submission, submission["xml"]),
        [snapshot({**solution, "name": step.id}, task_variants.step_reference(guide, step))])
    start = task_variants.start_check(guide, step)
    later = set(start["later"]) if start else set()
    return {**bundle, "guideCheck": {
        "stepId": step.id, "allowExtras": step.allow_extras, "previousIssues": previous_issues,
        "cells": [cell.model_dump(by_alias=True) for cell in step.cells if cell.cell_id not in later],
        **({"start": start} if start else {}),
    }}


async def active_step(run_id, step_id, guide_step_id, user):
    """The learner may only work on the first open step."""
    _run, _template, step, state = await step_context(run_id, step_id, user, require_available=True)
    if step["kind"] != "task" or not state.get("modelId"):
        raise not_found()
    if state.get("completedAt"):
        raise conflict("This station is already completed.")
    await models.ensure_task_questionnaire_completed(state["modelId"])
    model = await models.get_model(UUID(state["modelId"]), user)
    guide, release = await guided_variant(model)
    current = next((row for row in guide.steps if not is_done(state, row.id)), None) if guide else None
    if current is None or current.id != guide_step_id:
        raise ApiError(409, "GUIDE_STEP_CHANGED", "This step is not the current one. Reload the guide.")
    return model, guide, release, current


async def mark(run_id, step_id, guide_step_id, field):
    key = f"guide.{guide_step_id}.{field}"
    await update_step_state(run_id, step_id, {key: utcnow()}, {key: {"$exists": False}})


async def act(run_id, step_id, guide_step_id, action, user):
    model, _guide, _release, step = await active_step(run_id, step_id, guide_step_id, user)
    if action == "acknowledge" and step.trigger != "button":
        raise conflict("This step is completed by the model, not by confirmation.")
    await mark(run_id, step_id, guide_step_id, "doneAt" if action == "acknowledge" else "hintAt")
    return await get_model_context(model["id"], user)


async def start_check(run_id, step_id, body, user):
    model, guide, release, step = await active_step(run_id, step_id, body.guide_step_id, user)
    if step.trigger != "auto":
        raise conflict("This step needs no check.")
    return await launch({"runId": str(run_id), "stepId": str(step_id)}, user, model["taskVersion"], release, guide, step, {
        "modelId": model["id"], "versionId": model["latestVersionId"], "name": model["name"], "xml": body.xml,
    }, body.previous_issues)


async def launch(scope, user, reference, release, guide, step, submission, previous_issues):
    check_id, now = f"guide-{uuid4()}", utcnow()
    encoded = encode(await check_input(check_id, reference, release, guide, step, submission, previous_issues))
    await db.learning_path_guide_checks.insert_one({
        "_id": check_id, **scope, "guideStepId": step.id, "learnerId": user.id, "hidden": step.feedback == "hidden",
        "repeated": HIDDEN_ISSUE in previous_issues,
        "createdAt": now, "expiresAt": now + CHECK_LIFETIME,
    })
    await dagu.start_workflow(WORKFLOW, {"evaluation_id": check_id, "evaluation_input": encoded}, run_id=check_id)
    return GuideCheckState(id=check_id, state="running")


async def start_draft_check(task_id, body, user):
    """Test run of the task editor: the draft is checked as it is and no progress is kept."""
    await _editable_task(task_id, user)
    guide = next((row for row in body.data.variants if row.id == body.variant_id), None)
    step = next((row for row in guide.steps if row.id == body.guide_step_id), None) if guide else None
    if step is None or step.trigger != "auto":
        raise conflict("This step needs no check.")
    draft = {**body.model_dump(mode="json", by_alias=True, include={"workspace_languages", "data"}), "_id": str(uuid4())}
    return await launch({"taskId": str(task_id)}, user, {"taskId": str(task_id), "versionId": draft["_id"]}, draft, guide, step, {
        "modelId": str(uuid4()), "versionId": str(uuid4()), "name": "Test run", "xml": body.xml,
    }, body.previous_issues)


async def get_draft_check(task_id, check_id, user):
    await _editable_task(task_id, user)
    return await _check_state({"_id": check_id, "taskId": str(task_id)}, user)


async def _editable_task(task_id, user):
    if not user.is_admin:
        raise ApiError(403, "FORBIDDEN", "This action requires administrator access.")
    await tasks.get_task(task_id, user)


async def get_check(run_id, step_id, check_id, user):
    return await _check_state({"_id": check_id, "runId": str(run_id), "stepId": str(step_id)}, user)


async def _check_state(scope, user):
    check = await db.learning_path_guide_checks.find_one({**scope, "learnerId": user.id})
    if check is None:
        raise not_found()
    check_id = check["_id"]
    raw = await dagu.find_run(WORKFLOW, check_id)
    run = evaluations._dag_run(raw) if raw else {}
    state = evaluations._state(run.get("statusLabel") or run.get("status"))
    if state in ("queued", "running", "unknown"):
        late = utcnow() - check["createdAt"] > CHECK_TIMEOUT
        return GuideCheckState(id=check_id, state="failed" if late else "running")
    if state != "succeeded":
        return GuideCheckState(id=check_id, state="failed")
    answer = (await dagu.get_run_outputs(WORKFLOW, check_id)).get("answer")
    if not isinstance(answer, dict) or answer.get("schema") != "pirate-feedback/v1" or answer.get("stepId") != check["guideStepId"]:
        raise ApiError(503, "DAGU_INVALID_RESPONSE", "The workflow did not return a valid guide answer.")
    if answer["verdict"] == "done" and "runId" in check:
        await mark(check["runId"], check["stepId"], check["guideStepId"], "doneAt")
    if check.get("hidden") and answer["verdict"] != "done":
        # Neither the kind nor the place nor the number of mistakes may leave the server.
        return GuideCheckState.model_validate({"id": check_id, "state": "succeeded", "result": {
            "verdict": "attention", "met": 0, "expected": 0, "cellIds": [], "offerHint": check["repeated"],
            "message": {"tone": "attention", "text": HIDDEN_TEXT, "issueKey": HIDDEN_ISSUE},
        }})
    return GuideCheckState.model_validate({"id": check_id, "state": "succeeded", "result": {
        "verdict": answer["verdict"], "met": answer["met"], "expected": answer["expected"], "message": answer["message"],
        "cellIds": answer["focus"]["cellIds"], "offerHint": answer["next"] == "offer_hint",
    }})
