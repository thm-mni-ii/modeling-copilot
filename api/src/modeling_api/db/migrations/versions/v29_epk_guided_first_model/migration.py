"""Release “Urlaubsantrag” with guided steps and use it in the EPK learning path; opened models keep their release."""

from modeling_api.db.client import db
from modeling_api.db.migrations import require_completed, run_migration
from modeling_api.db.migrations.resources import load_data
from modeling_api.db.store import next_version_number, utcnow
from modeling_api.schemas.guides import TaskGuide
from modeling_api.schemas.tasks import TaskVersion

MIGRATION_ID = "29_epk_guided_first_model"
PREREQUISITE = "28_lecture_scenarios"
PATH_ID = "282770f3-f166-4119-a97c-a8df1346fae4"
STATION_ID = "d34a6452-7861-45d3-aaa0-bc165037f045"
TASK_ID = "badf0e12-9f95-486d-83c4-ed85351421c1"
PREVIOUS_RELEASE_ID = "cb87af63-d66f-4bac-b8f2-7aaa3621fd8a"
RELEASE_ID = "5d0c1f6e-7a3b-4e52-9c84-2b6f0e9d3a71"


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
    task = await db.task.find_one({"_id": TASK_ID})
    previous = await db.task_version.find_one({"_id": PREVIOUS_RELEASE_ID, "taskId": TASK_ID, "kind": "release"})
    station = await db.learning_path_template_steps.find_one({"_id": STATION_ID, "templateId": PATH_ID})
    path = await db.learning_path_templates.find_one({"_id": PATH_ID})
    # Content an admin has changed since stays; an interrupted run may already have published the release.
    if (not task or not previous or not station or not path or station.get("archivedAt")
            or {task["latestVersionId"], task["latestReleaseId"]} - {PREVIOUS_RELEASE_ID, RELEASE_ID}
            or station["task"]["releaseId"] != PREVIOUS_RELEASE_ID):
        print("The EPK station Urlaubsantrag is missing or was changed; keeping it.")
        return 0

    solution = previous["data"]["sampleSolutions"][0]
    model = await db.model_versions.find_one({"_id": solution["versionId"], "modelId": solution["modelId"]})
    if not model:
        raise RuntimeError("The sample solution of Urlaubsantrag is missing.")
    guide = {"referenceXml": model["data"]["xml"], **load_data(MIGRATION_ID, "steps.json")}
    TaskGuide.model_validate(guide)
    now = utcnow()
    release = {
        **{key: value for key, value in previous.items() if key not in {"_id", "createdAt"}},
        "versionNumber": next_version_number(previous["versionNumber"], "release"),
        "releaseName": "Geführtes erstes Modell",
        "data": {**previous["data"], "guide": guide},
    }
    # The guide is stored in the shape of this migration; 31_task_variants turns it into a variant.
    TaskVersion.model_validate({"id": RELEASE_ID, "createdAt": now, **release, "data": previous["data"]})

    print(f'{"Publish" if apply else "Would publish"}: {task["name"]} {release["versionNumber"]} with guided steps')
    print(f'{"Update" if apply else "Would update"}: station {station["title"]} of {path["title"]}')
    if not apply:
        return 2
    await db.task_version.update_one({"_id": RELEASE_ID}, {"$setOnInsert": {**release, "createdAt": now}}, upsert=True)
    result = await db.task.update_one(
        {"_id": TASK_ID, "latestVersionId": task["latestVersionId"], "latestReleaseId": task["latestReleaseId"]},
        {"$set": {"latestVersionId": RELEASE_ID, "latestReleaseId": RELEASE_ID}},
    )
    if not result.matched_count:
        raise RuntimeError("Urlaubsantrag changed during the migration. Run it again.")
    # The station goes last: until it refers to the new release, an interrupted run can resume.
    result = await db.learning_path_templates.update_one(
        {"_id": PATH_ID, "revision": path["revision"]}, {"$inc": {"revision": 1}, "$set": {"updatedAt": now}},
    )
    if not result.matched_count:
        raise RuntimeError("The EPK learning path changed during the migration. Run it again.")
    result = await db.learning_path_template_steps.update_one(
        {"_id": STATION_ID, "task.releaseId": PREVIOUS_RELEASE_ID},
        {"$set": {"task.releaseId": RELEASE_ID, "updatedAt": now}},
    )
    if not result.matched_count:
        raise RuntimeError("The station Urlaubsantrag changed during the migration. Run it again.")
    return 2
