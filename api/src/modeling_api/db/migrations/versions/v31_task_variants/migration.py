"""Make the plain text and the complete solution the task itself; guides and highlighted texts become variants of it.

Stations, opened models and their evaluations keep working on exactly what they showed before.
"""

from uuid import NAMESPACE_URL, uuid5

from lxml import etree, html

from modeling_api.db.client import db
from modeling_api.db.migrations import require_completed, run_migration
from modeling_api.db.migrations.resources import load_data
from modeling_api.db.store import utcnow
from modeling_api.schemas.guides import TaskVariant
from modeling_api.services.task_documents import task_document
from modeling_api.services.task_variants import BLANK_MODEL, cell_ids, checked_steps, cut, migrated

MIGRATION_ID = "31_task_variants"
PREREQUISITE = "30_epk_final_survey"
GUIDED, HIGHLIGHTED = "guided", "highlighted"
SEED_OWNER = "1"


async def migrate(*, apply=False):
    await require_completed(PREREQUISITE)
    previous = await db.schema_migrations.find_one({"_id": MIGRATION_ID})
    if previous and previous.get("status") == "completed":
        print(f"{MIGRATION_ID} already completed; skipping.")
        return 0
    if not apply:
        return await convert(apply=False)
    return await run_migration(MIGRATION_ID, lambda: convert(apply=True))


def plain_text(source, passages):
    """The text without highlighting and links to model elements; the same string if it has neither."""
    root = html.fragment_fromstring(source or "<p></p>", create_parent="div")
    colored = [span for span in root.iter("span") if "color" in span.get("style", "")]
    linked = [span for span in root.iter("span") if span.get("data-task-element-type") or span.get("data-task-connection-type")]
    marks = list(root.iter("mark"))
    if not (colored or linked or marks):
        return source
    # Bold and italics inside a colored term belong to its highlighting; elsewhere they structure the text.
    emphasis = [row for span in colored for row in span.iter("strong", "b", "em", "i", "u")]
    for element in dict.fromkeys([*emphasis, *colored, *linked, *marks]):
        element.drop_tag()
    text = (root.text or "") + "".join(html.tostring(child, encoding="unicode") for child in root)
    for passage in passages:
        if text.count(passage["find"]) == 1:
            text = text.replace(passage["find"], passage["replace"])
    return text


def split(data, passages):
    """(changed task data, variants) of a version; no variants if it already is a plain task."""
    guide, source = data.get("guide"), data["contentHtml"]
    text = plain_text(source, passages)
    own_text = source if text != source else None
    variants = [{**migrated(guide), "contentHtml": own_text}] if guide else []
    if own_text:
        variants.append({
            "id": HIGHLIGHTED, "name": "Highlighted text", "learningGoal": "Practise the notation: the terms to model are already highlighted.",
            "contentHtml": own_text, "showText": True, "startModel": None, "referenceXml": BLANK_MODEL, "steps": [],
        })
    if not variants:
        return data, []
    changed = {key: value for key, value in data.items() if key != "guide"}
    return {**changed, "contentHtml": text, "contentDocument": task_document(text), "variants": variants}, variants


async def add_solution(version, data, *, apply):
    """The guide already ends with the complete model: publish it as the sample solution the task lacked."""
    guided = next((TaskVariant.model_validate(row) for row in data["variants"] if row["id"] == GUIDED), None)
    steps = checked_steps(guided) if guided else []
    if data["sampleSolutions"] or not steps:
        return data
    xml = etree.tostring(cut(guided.reference_xml, cell_ids(steps[-1])), encoding="unicode")
    task = await db.task.find_one({"_id": version["taskId"]})
    name, owner, now = f'{task["name"]} – Sample Solution', version.get("createdBy") or SEED_OWNER, utcnow()
    model_id = str(uuid5(NAMESPACE_URL, f"{MIGRATION_ID}:{version['_id']}:model"))
    version_id = str(uuid5(NAMESPACE_URL, f"{MIGRATION_ID}:{version['_id']}:version"))
    # Models refer to releases only.
    reference = {"taskId": version["taskId"], "versionId": version["_id"]} if version["kind"] == "release" else None
    print(f'{"Add" if apply else "Would add"}: {name}')
    if apply:
        await db.model_versions.update_one({"_id": version_id}, {"$setOnInsert": {
            "modelId": model_id, "kind": "release", "releaseName": "Release 1.0", "versionNumber": "1.0", "description": None,
            "baseReleaseId": None, "patches": [], "createdAt": now, "createdBy": owner, "taskVersion": reference, "taskEditVersionId": None,
            "workspaceLanguages": version.get("workspaceLanguages", []),
            "data": {"format": "maxgraph-xml", "version": "1", "name": name, "xml": xml},
        }}, upsert=True)
        await db.models.update_one({"_id": model_id}, {"$setOnInsert": {
            "name": name, "ownerId": owner, "latestVersionId": version_id, "taskVersion": reference, "taskVariantId": None, "preferences": {},
            "taskEditRevision": 0, "taskEditVersionId": None, "archivedAt": None, "createdAt": now, "updatedAt": now,
        }}, upsert=True)
    return {**data, "sampleSolutions": [{"modelId": model_id, "versionId": version_id}]}


async def convert(*, apply):
    changed = 0
    passages = load_data(MIGRATION_ID, "plain_text.json")["passages"]
    # An interrupted run has already converted some versions.
    found = {identity: set(await db.task_version.distinct("_id", {"data.variants.id": identity})) for identity in (GUIDED, HIGHLIGHTED)}
    # Checkpoints and historical releases included: opened models keep the release they started with.
    async for version in db.task_version.find({"data.variants.0": {"$exists": False}}):
        data, variants = split(version["data"], passages)
        if not variants:
            if "guide" in version["data"] and apply:
                await db.task_version.update_one({"_id": version["_id"]}, {"$unset": {"data.guide": ""}})
            continue
        for variant in variants:
            TaskVariant.model_validate(variant)
            found[variant["id"]].add(version["_id"])
        data = await add_solution(version, data, apply=apply)
        print(f'{"Convert" if apply else "Would convert"}: task version {version["_id"]} ({", ".join(variant["id"] for variant in variants)})')
        if apply:
            result = await db.task_version.update_one({"_id": version["_id"], "data": version["data"]}, {"$set": {"data": data}})
            if not result.matched_count:
                raise RuntimeError(f'Task version {version["_id"]} changed during the migration. Run it again.')
        changed += 1

    # Only models of a learning path were guided; models from the catalog show the text without steps.
    path_models = await db.learning_path_run_steps.distinct("modelId", {"modelId": {"$ne": None}})
    guided = {"_id": {"$in": path_models}, "taskVersion.versionId": {"$in": sorted(found[GUIDED])}}
    changed += await assign(GUIDED, found[GUIDED], found[GUIDED], guided, apply=apply)
    changed += await assign(HIGHLIGHTED, found[HIGHLIGHTED] - found[GUIDED], found[HIGHLIGHTED], {"$nor": [guided]}, apply=apply)
    return changed


async def assign(variant_id, station_releases, versions, models, *, apply):
    """Let stations, models and evaluations of these versions name the variant they have been using all along."""
    unassigned = {"$exists": False}
    stations = {"task.releaseId": {"$in": sorted(station_releases)}, "task.variantId": unassigned}
    templates = await db.learning_path_template_steps.distinct("templateId", stations)
    models = {"$and": [models, {"taskVersion.versionId": {"$in": sorted(versions)}, "taskVariantId": unassigned}]}
    model_ids = await db.models.distinct("_id", models)
    evaluations = {"modelId": {"$in": model_ids}, "taskVersionId": {"$in": sorted(versions)}, "taskVariantId": unassigned}
    counts = [await db.learning_path_template_steps.count_documents(stations), len(model_ids), await db.evaluations.count_documents(evaluations)]
    if not any(counts):
        return 0
    print(f'{"Assign" if apply else "Would assign"} {variant_id}: {counts[0]} stations, {counts[1]} models, {counts[2]} evaluations')
    if apply:
        now = utcnow()
        # An editor that is still open must reload; it would save the stations without their variant.
        await db.learning_path_templates.update_many({"_id": {"$in": templates}}, {"$inc": {"revision": 1}, "$set": {"updatedAt": now}})
        await db.learning_path_template_steps.update_many(stations, {"$set": {"task.variantId": variant_id, "updatedAt": now}})
        # Evaluations first: an interrupted run finds them through their models.
        await db.evaluations.update_many(evaluations, {"$set": {"taskVariantId": variant_id}})
        await db.models.update_many(models, {"$set": {"taskVariantId": variant_id}})
    return sum(counts)
