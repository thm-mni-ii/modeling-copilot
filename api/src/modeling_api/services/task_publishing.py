"""Publishing a task: new starters get the release, begun work only what fits its own languages, start model and steps.

A model always points to one complete, immutable task state. Where begun work keeps its foundation but takes over a
changed text or sample solution, that combination is composed and stored as a release of its own. `task_updates`
holds, per state, where its models may ("offer") or will ("enforce") go when they are next opened.
"""

import json
import logging
from collections import Counter
from copy import deepcopy
from typing import NamedTuple

from modeling_api.core.errors import ApiError, conflict
from modeling_api.db.client import db
from modeling_api.db.store import new_id, utcnow
from modeling_api.schemas.guides import TaskVariant
from modeling_api.schemas.tasks import TaskData, TaskRollout
from modeling_api.services import task_edit_history, task_variants, tasks
from modeling_api.services.task_documents import task_document

logger = logging.getLogger(__name__)
EVALUATION_FIELDS = ("sampleSolutions", "evaluationWorkflows")
TEXT_FIELDS = ("contentHtml", "contentDocument")
# Names and goals only help authors; changing them is no change for anybody's work.
AUTHOR_FIELDS = ("name", "learningGoal")


def _data(version):
    return TaskData.model_validate(version["data"]).model_dump(mode="json", by_alias=True)


def text_of(version):
    """The texts learners read, by variant; "" is the complete task and None inherits it."""
    data = version["data"]
    return {"": task_document(data["contentHtml"]),
            **{row["id"]: row["contentHtml"] and task_document(row["contentHtml"]) for row in _data(version)["variants"]}}


def evaluation_of(version):
    data = _data(version)
    return [data[field] for field in EVALUATION_FIELDS]


def languages_of(version):
    return {(row["languageId"], row["versionId"], row.get("source")) for row in version.get("workspaceLanguages", [])}


def foundation_of(version):
    """What begun work rests on. Fields that are added to a task later belong here until someone decides otherwise."""
    data = _data(version)
    return {
        "languages": sorted(map(str, languages_of(version))),
        "settings": {key: value for key, value in data.items() if key not in (*TEXT_FIELDS, *EVALUATION_FIELDS, "variants")},
        "variants": {row["id"]: {key: value for key, value in row.items() if key not in (*AUTHOR_FIELDS, "contentHtml")}
                     for row in data["variants"]},
    }


def composed(state, new, *, text, evaluation):
    """`state` with the texts and/or the evaluation of `new`; its foundation never changes."""
    data = deepcopy(state["data"])
    if text:
        data["contentHtml"] = new["data"]["contentHtml"]
        data["contentDocument"] = task_document(data["contentHtml"])
        texts = {row["id"]: row.get("contentHtml") for row in new["data"].get("variants") or []}
        for row in data.get("variants") or []:
            row["contentHtml"] = texts.get(row["id"], row.get("contentHtml"))
    if evaluation:
        data.update({field: deepcopy(new["data"].get(field, [])) for field in EVALUATION_FIELDS})
    return {"workspaceLanguages": state.get("workspaceLanguages", []), "data": data}


def same_state(left, right):
    return text_of(left) == text_of(right) and evaluation_of(left) == evaluation_of(right)


def covers(new, state):
    """Whether `new` offers everything in `state`, so that no state of its own is needed."""
    # Rooms and copies of releases from before the variants rely on their default variant.
    if state.get("defaultVariantId"):
        return False
    wanted, offered = foundation_of(state), foundation_of(new)
    known = {"": None, **wanted["variants"]}
    return (wanted["languages"] == offered["languages"] and wanted["settings"] == offered["settings"]
            and all(offered["variants"].get(key) == value for key, value in wanted["variants"].items())
            and text_of(state) == {key: value for key, value in text_of(new).items() if key in known}
            and evaluation_of(state) == evaluation_of(new))


# Models that receive changes of their task

def _takes_updates(model):
    # Rooms hold a copy of the task for the whole group; test models belong to the release they examine.
    preferences = model.get("preferences") or {}
    return bool(model.get("taskVersion")) and not preferences.get("collab") and not preferences.get("evaluationLab")


async def begun_models(task_id):
    """Models a learner has begun and not completed, by state and variant; archived ones are listed with 0."""
    solutions = set(await db.task_version.distinct("data.sampleSolutions.modelId", {"taskId": task_id}))
    fields = {"taskVersion": 1, "taskVariantId": 1, "archivedAt": 1, "preferences.collab": 1, "preferences.evaluationLab": 1}
    models = [model async for model in db.models.find({"taskVersion.taskId": task_id}, fields)
              if _takes_updates(model) and model["_id"] not in solutions]
    done = set(await db.learning_path_run_steps.distinct(
        "modelId", {"modelId": {"$in": [model["_id"] for model in models]}, "completedAt": {"$ne": None}}))
    result = {}
    for model in models:
        if model["_id"] not in done:
            variants = result.setdefault(model["taskVersion"]["versionId"], Counter())
            variants[model.get("taskVariantId")] += not model.get("archivedAt")
    return result


async def _enforced(version_id):
    """Follow the changes that take effect without a decision."""
    while edge := await db.task_updates.find_one({"_id": version_id, "mode": "enforce"}):
        version_id = edge["toVersionId"]
    return version_id


# Consequences of a release

class State(NamedTuple):
    version: dict
    # Begun models by variant.
    models: Counter
    text_reason: str | None
    evaluation_reason: str | None
    # An earlier offer that has not been accepted yet.
    offered: dict | None


async def _text_reason(state, new):
    try:
        await tasks.validate_references(composed(state, new, text=True, evaluation=False))
    except ApiError as error:
        return f"The new text does not fit the modeling language of this work: {error.message}"
    return None


async def _evaluation_reason(state, new):
    if {row[:2] for row in languages_of(state)} != {row[:2] for row in languages_of(new)}:
        return "This work uses other modeling languages than the new sample solution, so the two cannot be compared."
    solutions = await tasks.solution_models(new["data"].get("sampleSolutions") or [])
    try:
        for row in _data(state)["variants"]:
            task_variants.check_release(TaskVariant.model_validate(row), solutions)
    except ApiError as error:
        return f"The new sample solution does not fit the start model or steps of this work: {error.message}"
    return None


async def states_of(task_id, new):
    """Every state models work on, after the changes that already apply to them."""
    models = {}
    for version_id, variants in sorted((await begun_models(task_id)).items()):
        models.setdefault(await _enforced(version_id), Counter()).update(variants)
    result = []
    for version_id, count in models.items():
        version = await db.task_version.find_one({"_id": version_id, "taskId": task_id})
        if version is None:
            continue
        result.append(State(version, count, await _text_reason(version, new), await _evaluation_reason(version, new),
                            await db.task_updates.find_one({"_id": version_id, "mode": "offer"})))
    return result


def _text_for(version, variant_id):
    return task_variants.data_for(version["data"], variant_id)["contentHtml"]


def _texts(version):
    names = {row["id"]: row["name"] for row in version["data"].get("variants") or []}
    return {None: version["data"]["contentHtml"],
            **{names[row["id"]]: row["contentHtml"] for row in version["data"].get("variants") or [] if row.get("contentHtml") is not None}}


def _foundation_changes(previous, new):
    before, after = foundation_of(previous), foundation_of(new)
    changes = []
    if before["languages"] != after["languages"]:
        changes.append("Modeling language: existing drawings consist of elements of the language they were started in.")
    if before["settings"] != after["settings"]:
        changes.append("Support while modeling: it stays the same while someone is working.")
    names = {row["id"]: row["name"] for version in (previous, new) for row in version["data"].get("variants") or []}
    changed = [names[key] for key in names if before["variants"].get(key) != after["variants"].get(key)]
    if changed:
        listed = ", ".join(f"“{name}”" for name in changed)
        changes.append(f"Start model or steps of {listed}: they are already part of the drawing and of the learner's progress.")
    return changes


def _hints(previous, new, text_changed):
    old_rows, hints = {row["id"]: row for row in _data(previous)["variants"]}, []
    main_changed = text_of(previous)[""] != text_of(new)[""]
    language_changed = languages_of(previous) != languages_of(new)
    if text_changed and _foundation_changes(previous, new):
        hints.append("Begun work keeps its language, start model and steps. Check that the new text also makes sense there.")
    for row in _data(new)["variants"]:
        old = old_rows.get(row["id"])
        if old and main_changed and row["contentHtml"] is not None and row["contentHtml"] == old["contentHtml"]:
            hints.append(f"Variant “{row['name']}” has its own text, which has not changed. Corrections of the task text are missing there.")
        if old and language_changed and (row["startModel"] or row["steps"]) and (row["startModel"], row["referenceXml"]) == (old["startModel"], old["referenceXml"]):
            hints.append(f"Start model and steps of variant “{row['name']}” were drawn in the previous modeling language. Check them.")
    return hints


# Learning-path stations always start with the current release

def station_problem(settings, release):
    """Why a station cannot use this release; `settings` is the stored `task` of the step."""
    data = release["data"]
    if settings.get("variantId") and all(row["id"] != settings["variantId"] for row in data.get("variants") or []):
        return "uses a variant that this state of the task does not contain"
    if not data.get("sampleSolutions") and (settings.get("minimumScorePercent") is not None or settings.get("helpFeedback")):
        return "evaluates automatically, which needs a sample solution"
    return None


async def stations_of(task_id):
    """(step, path title) of every active station with this task."""
    steps = await db.learning_path_template_steps.find({"kind": "task", "task.taskId": task_id, "archivedAt": None}).to_list(None)
    paths = {path["_id"]: path["title"] async for path in db.learning_path_templates.find(
        {"_id": {"$in": [step["templateId"] for step in steps]}}, {"title": 1})}
    return [(step, paths[step["templateId"]]) for step in steps if step["templateId"] in paths]


async def analyse(task, new):
    """(preview, states) of publishing `new`, the validated fields of a task version."""
    previous = await db.task_version.find_one({"_id": task["latestReleaseId"]}) if task.get("latestReleaseId") else None
    states = await states_of(task["id"], new)
    stations = await stations_of(task["id"])
    problems = [f"Station “{step['title']}” of the learning path “{title}” {problem}. Change the station first."
                for step, title in stations if (problem := station_problem(step["task"], new))]
    text_changed = bool(previous) and text_of(previous) != text_of(new)
    evaluation_changed = bool(previous) and evaluation_of(previous) != evaluation_of(new)

    def part(changed, reason_of, differs):
        blocked = Counter()
        affected = 0
        for state in states if changed else []:
            count = sum(number for variant, number in state.models.items() if differs(state.version, variant))
            if reason := reason_of(state) if count else None:
                blocked[reason] += count
            else:
                affected += count
        return {"changed": changed, "affected": affected, "blocked": [{"models": count, "reason": reason} for reason, count in blocked.items()]}

    before, after = _texts(previous) if previous else {}, _texts(new)
    return {
        "started": sum(state.models.total() for state in states),
        "stations": [f"{step['title']} ({title})" for step, title in stations],
        "text": part(text_changed, lambda state: state.text_reason, lambda state, variant: task_document(
            _text_for(state, variant)) != task_document(_text_for(composed(state, new, text=True, evaluation=False), variant))),
        "evaluation": part(evaluation_changed, lambda state: state.evaluation_reason,
                           lambda state, _variant: evaluation_of(state) != evaluation_of(new)),
        "newStartersOnly": _foundation_changes(previous, new) if previous else [],
        "texts": [{"name": name, "before": before[name], "after": html} for name, html in after.items()
                  if text_changed and name in before and task_document(before[name]) != task_document(html)],
        "hints": _hints(previous, new, text_changed) if previous else [],
        "problems": problems,
    }, states


async def preview(task_id, body, user):
    task, new = await tasks.prepare_version(task_id, body, user)
    return (await analyse(task, new))[0]


# Publishing

class _Composer:
    """Stores the composed states of one release, each of them once."""

    def __init__(self, release, user_id):
        self.release, self.user_id, self.known, self.numbers = release, user_id, {}, Counter()

    async def store(self, state, content):
        content = {**content, "defaultVariantId": state.get("defaultVariantId")}
        if covers(self.release, content):
            return self.release["id"]
        key = json.dumps([foundation_of(content), text_of(content), evaluation_of(content), content["defaultVariantId"]], sort_keys=True)
        if key in self.known:
            return self.known[key]
        root = await db.task_version.find_one({"_id": state.get("derivedFrom") or state["_id"]}, {"versionNumber": 1})
        self.numbers[root["_id"]] += 1
        suffix = f".{self.numbers[root['_id']]}" if self.numbers[root["_id"]] > 1 else ""
        version = {
            "_id": new_id(), "taskId": self.release["taskId"], "createdBy": self.user_id, "createdAt": utcnow(),
            "versionNumber": f"{root['versionNumber']}+{self.release['versionNumber']}{suffix}", "kind": "release",
            "releaseName": None, "description": None, "derivedFrom": root["_id"],
            "workspaceLanguages": content["workspaceLanguages"], "data": content["data"],
            **({"defaultVariantId": content["defaultVariantId"]} if content["defaultVariantId"] else {}),
        }
        await db.task_version.insert_one(version)
        self.known[key] = version["_id"]
        return version["_id"]


async def _connect(state_id, target_id, mode, user_id):
    await db.task_updates.replace_one({"_id": state_id}, {
        "_id": state_id, "toVersionId": target_id, "mode": mode, "createdBy": user_id, "createdAt": utcnow(),
    }, upsert=True)


async def _route(state, release, rollout, text_changed, composer, user_id):
    """Decide what the models of one state will and may receive."""
    enforced = {"text": rollout.text == "enforce" and text_changed and not state.text_reason,
                "evaluation": rollout.evaluation == "all" and not state.evaluation_reason}
    # An offer nobody has answered yet stays, unless this release changes the text once more.
    still_offered = not text_changed and state.offered is not None
    offered = (rollout.text == "offer" and text_changed or still_offered) and not state.text_reason
    applied = composed(state.version, release, **enforced)
    source = state.version["_id"]
    if not same_state(applied, state.version):
        target = await composer.store(state.version, applied)
        await _connect(source, target, "enforce", user_id)
        source = target
    else:
        await db.task_updates.delete_one({"_id": source})
    if offered:
        full = composed(state.version, release, text=True, evaluation=enforced["evaluation"])
        if not same_state(full, applied):
            await _connect(source, await composer.store(state.version, full), "offer", user_id)


async def publish(task, release, preview, states, user):
    """Everything that follows from a stored release. Repeating it after an interruption is harmless."""
    composer = _Composer(release, user.id)
    rollout = TaskRollout.model_validate(release.get("rollout") or {})
    for state in states:
        if state.version["_id"] != release["id"]:
            await _route(state, release, rollout, preview["text"]["changed"], composer, user.id)
    await _carry_glossaries(task, release, user)
    # New starters come last: a failure before this point leaves them on the previous release.
    await db.learning_path_template_steps.update_many(
        {"kind": "task", "task.taskId": task["id"], "archivedAt": None},
        {"$set": {"task.releaseId": release["id"], "updatedAt": utcnow()}},
    )
    await db.task.update_one({"_id": task["id"]}, {"$set": {"latestReleaseId": release["id"]}})


async def _carry_glossaries(task, release, user):
    from modeling_api.services.synonym_glossary import carry_entries

    previous = await db.task_version.find_one({"_id": task["latestReleaseId"]}) if task.get("latestReleaseId") else None
    before = previous["data"].get("sampleSolutions", []) if previous else []
    after = release["data"]["sampleSolutions"]
    removed, added = [row for row in before if row not in after], [row for row in after if row not in before]
    for row in added:
        source = next((old for old in removed if old["modelId"] == row["modelId"]), removed[0] if len(removed) == len(added) == 1 else None)
        if source is None:
            continue
        try:
            await carry_entries(task["id"], source, row, user)
        except ApiError:
            # The decisions stay with the previous solution and can be imported by hand.
            logger.warning("Synonym decisions of task %s could not be carried over.", task["id"], exc_info=True)


# Begun work

async def _pending(model):
    """(source state, target state, mode, whether the learner has seen the text) of a change this model has not taken over."""
    from modeling_api.services.guides import is_complete
    from modeling_api.services.help_requests import OPEN_STAGES

    if not _takes_updates(model):
        return None
    source_id = model["taskVersion"]["versionId"]
    edge = await db.task_updates.find_one({"_id": source_id})
    station = await db.learning_path_run_steps.find_one({"modelId": model["_id"]}) if edge else None
    if edge is None or station and station.get("completedAt"):
        return None
    if station and await db.learning_path_help_requests.find_one({"modelId": model["_id"], "stage": {"$in": list(OPEN_STAGES)}}):
        # The passages marked in an open help request belong to the present text.
        return None
    target_id = await _enforced(source_id) if edge["mode"] == "enforce" else edge["toVersionId"]
    source, target = [await db.task_version.find_one({"_id": identity}) for identity in (source_id, target_id)]
    if source is None or target is None:
        # An incomplete change must never keep anybody from opening their work.
        logger.error("Task update of state %s points to a missing state.", source_id)
        return None
    if edge["mode"] == "offer" and not _text_differs(source, target, model):
        # Only the text of another variant changed.
        return None
    variant = task_variants.find(source["data"], model.get("taskVariantId"))
    seen = variant is None or variant.show_text or not variant.steps or is_complete(variant, station or {})
    # A text that only appears after the steps can change without anybody noticing or having to decide.
    return source, target, edge["mode"] if seen else "enforce", seen


def _text_differs(source, target, model):
    return task_document(_text_for(source, model.get("taskVariantId"))) != task_document(_text_for(target, model.get("taskVariantId")))


async def pending_update(model):
    """What the owner of a model is told about a change of its task, or None. Never shows the sample solution."""
    found = await _pending(model)
    if found is None:
        return None
    source, target, mode, seen = found
    text = seen and _text_differs(source, target, model)
    return {"fromVersionId": source["_id"], "mode": mode, "text": text, "evaluation": evaluation_of(source) != evaluation_of(target),
            "before": _text_for(source, model.get("taskVariantId")) if text else None,
            "after": _text_for(target, model.get("taskVariantId")) if text else None}


async def apply_update(model, from_version_id, user):
    """Move a model to the state it was shown. The drawing, its versions and the learner's progress stay untouched."""
    if not model.get("taskVersion") or model["taskVersion"]["versionId"] != from_version_id:
        # A repeated request, or another tab was faster.
        if any(row["versionId"] == from_version_id for row in model.get("taskStates") or []):
            return
        raise conflict("The task of this model changed. Reload the model.")
    found = await _pending(model)
    if found is None:
        raise conflict("There is no change of the task to take over.")
    source, target, mode, _seen = found
    changes = {"taskVersion": {"taskId": model["taskVersion"]["taskId"], "versionId": target["_id"]}}
    revision = model.get("taskEditRevision") or 0
    if revision and _text_differs(source, target, model):
        moved = await task_edit_history.carry_over(
            {**model, "id": model["_id"]}, task_document(_text_for(target, model.get("taskVariantId"))), user)
        changes |= {"taskEditVersionId": moved["_id"], "taskEditRevision": moved["revision"],
                    # Edits from before the first change are replayed on the text they were made in.
                    "taskEditBase": model.get("taskEditBase") or model["taskVersion"]}
    result = await db.models.update_one(
        {"_id": model["_id"], "ownerId": user.id, "taskVersion.versionId": from_version_id,
         "taskEditRevision": revision if revision else {"$in": [0, None]}},
        {"$set": changes, "$push": {"taskStates": {"versionId": from_version_id, "until": utcnow(),
                                                   "by": "lecturer" if mode == "enforce" else "learner"}}})
    if not result.matched_count:
        raise conflict("The model changed in another session. Reload it.")


async def usage(task_id):
    """How many begun models rest on which release."""
    states = {version_id: variants.total() for version_id, variants in (await begun_models(task_id)).items()}
    roots = {row["_id"]: row.get("derivedFrom") or row["_id"] async for row in db.task_version.find({"_id": {"$in": list(states)}}, {"derivedFrom": 1})}
    rows = {}
    for version_id, root in roots.items():
        row = rows.setdefault(root, {"versionId": root, "models": 0, "updated": 0})
        row["models"] += states[version_id]
        row["updated"] += states[version_id] if root != version_id else 0
    return [row for row in rows.values() if row["models"]]
