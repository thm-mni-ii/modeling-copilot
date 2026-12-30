"""Add the pirate-guided EPK introduction and place it before the first case study; runs and models stay unchanged."""

from modeling_api.db.client import db
from modeling_api.db.migrations import require_completed, run_migration
from modeling_api.db.migrations.resources import load_data
from modeling_api.db.store import utcnow
from modeling_api.schemas.learning_paths import LearningPathStep
from modeling_api.schemas.tasks import Task, TaskVersion
from modeling_api.services.learning_path_store import step_document

MIGRATION_ID = "26_epk_treasure_hunt"
PREREQUISITE = "25_survey_titles"
PATH_ID = "282770f3-f166-4119-a97c-a8df1346fae4"
NEXT_STATION_ID = "d34a6452-7861-45d3-aaa0-bc165037f045"


async def migrate(*, apply=False):
    await require_completed(PREREQUISITE)
    previous = await db.schema_migrations.find_one({"_id": MIGRATION_ID})
    if previous and previous.get("status") == "completed":
        print(f"{MIGRATION_ID} already completed; skipping.")
        return 0
    if not apply:
        return await publish(apply=False)
    return await run_migration(MIGRATION_ID, lambda: publish(apply=True))


async def publish(*, apply):
    now = utcnow()
    seed = load_data(MIGRATION_ID, "schatzsuche.json")
    task, version = seed["task"], seed["task"]["version"]
    task_fields = {key: value for key, value in task.items() if key not in {"id", "version"}}
    version_fields = {key: value for key, value in version.items() if key != "id"}
    Task.model_validate({"id": task["id"], "createdAt": now, **task_fields})
    # The guide is stored in the shape of this migration; 31_task_variants turns it into a variant.
    data = {key: value for key, value in version["data"].items() if key != "guide"}
    TaskVersion.model_validate({"id": version["id"], "createdAt": now, **version_fields, "data": data})
    station = LearningPathStep.model_validate(seed["station"])

    for reference in version["workspaceLanguages"]:
        if not await db.language_versions.find_one({
            "_id": reference["versionId"], "languageId": reference["languageId"], "kind": "release",
        }):
            print("The EPK language release is missing; skipping the guided introduction.")
            return 0
    print(f'{"Publish" if apply else "Would publish"}: {task["name"]}')
    if apply:
        for collection, identifier, fields in ((db.task_version, version["id"], version_fields), (db.task, task["id"], task_fields)):
            await collection.update_one({"_id": identifier}, {"$setOnInsert": {**fields, "createdAt": now}}, upsert=True)
    return 1 + await insert_station(station, now, apply=apply)


async def insert_station(station, now, *, apply):
    station_id = str(station.id)
    path = await db.learning_path_templates.find_one({"_id": PATH_ID})
    if not path or station_id in path["stepIds"]:
        print("The EPK learning path is missing or already contains the station; keeping it.")
        return 0
    # An admin may have moved or removed the case study; the introduction then follows the first station.
    position = path["stepIds"].index(NEXT_STATION_ID) if NEXT_STATION_ID in path["stepIds"] else 1
    print(f'{"Insert" if apply else "Would insert"} station {station.title} at position {position + 1} of {path["title"]}')
    if apply:
        await db.learning_path_template_steps.update_one(
            {"_id": station_id},
            {"$setOnInsert": {**step_document(station, PATH_ID), "archivedAt": None, "createdAt": now, "updatedAt": now}},
            upsert=True,
        )
        result = await db.learning_path_templates.update_one(
            {"_id": PATH_ID, "revision": path["revision"]},
            {"$push": {"stepIds": {"$each": [station_id], "$position": position}},
             "$inc": {"revision": 1}, "$set": {"updatedAt": now}},
        )
        if not result.modified_count:
            raise RuntimeError("The EPK learning path changed during the migration. Run it again.")
    return 1
