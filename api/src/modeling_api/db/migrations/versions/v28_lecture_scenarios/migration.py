"""Publish the lecture scenarios and order them in the existing task collection."""

from modeling_api.db.client import db
from modeling_api.db.migrations import require_completed, run_migration
from modeling_api.db.migrations.resources import load_data
from modeling_api.db.migrations.versions.v00_initial_data.definitions import SERM_ID, SYSTEM_OWNER_ID
from modeling_api.db.store import to_api, utcnow
from modeling_api.schemas.task_collections import TaskCollection
from modeling_api.schemas.tasks import Task, TaskVersion

MIGRATION_ID = "28_lecture_scenarios"
PREREQUISITE = "27_task_collections"
COLLECTION_ID = "6f1c2a7e-3b44-4c0e-9a57-1d2f8b6e0a12"
COLLECTION_NAME = "Datenmodellierung – Anwendungsszenarien Vorlesung"
HOTEL_TASK_ID = "85b7501e-aac0-5008-8ae5-77aba873c810"
HOTEL_NAME = "Hotelkette"
SERM_RELEASE_ID = "4b748971-57b5-575f-a744-8617241d081f"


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
    tasks = load_data(MIGRATION_ID, "scenarios.json")["tasks"]
    collection_filter = {"_id": COLLECTION_ID, "ownerId": SYSTEM_OWNER_ID}
    collection = await db.task_collections.find_one(collection_filter)
    if collection is None:
        raise RuntimeError(f"Required system task collection {COLLECTION_ID} is missing.")
    hotel_filter = {"_id": HOTEL_TASK_ID, "ownerId": SYSTEM_OWNER_ID}
    if await db.task.find_one(hotel_filter, {"_id": 1}) is None:
        raise RuntimeError(f"Required Hotelkette task {HOTEL_TASK_ID} is missing.")
    if await db.language_versions.find_one({
        "_id": SERM_RELEASE_ID, "languageId": SERM_ID, "kind": "release", "versionNumber": "2.0",
    }, {"_id": 1}) is None:
        raise RuntimeError(f"Required SERM release {SERM_RELEASE_ID} (2.0) is missing.")

    current_ids = collection["taskIds"]
    collection_fields = {
        "name": COLLECTION_NAME,
        "taskIds": [task["id"] for task in tasks] + [HOTEL_TASK_ID],
    }
    TaskCollection.model_validate({**to_api(collection), **collection_fields})

    now = utcnow()
    documents = []
    for task in tasks:
        task_id, release_id = task["id"], task["releaseId"]
        task_fields = {
            "name": task["name"],
            "parent": None,
            "ownerId": SYSTEM_OWNER_ID,
            "latestVersionId": release_id,
            "latestReleaseId": release_id,
            "visibility": "published",
            "archivedAt": None,
        }
        release_fields = {
            "taskId": task_id,
            "versionNumber": "1.0",
            "createdBy": SYSTEM_OWNER_ID,
            "kind": "release",
            "releaseName": "Vorlesung",
            "description": None,
            "workspaceLanguages": [
                {"languageId": SERM_ID, "versionId": SERM_RELEASE_ID, "source": "required"},
            ],
            "data": {
                "contentHtml": task["contentHtml"],
                "autonomyMode": "free",
                "connectionPreviewAllowed": False,
                "sampleSolutions": [],
                "evaluationWorkflows": [],
            },
        }
        Task.model_validate({"id": task_id, "createdAt": now, **task_fields})
        TaskVersion.model_validate({"id": release_id, "createdAt": now, **release_fields})
        documents.extend(((db.task_version, release_id, release_fields), (db.task, task_id, task_fields)))

    for target, identifier, fields in documents:
        existing = await target.find_one({"_id": identifier})
        if existing and any(existing.get(key) != value for key, value in fields.items()):
            raise RuntimeError(f"Existing document {identifier} differs; refusing to overwrite it.")

    print(f"{'Update' if apply else 'Would update'}: {COLLECTION_NAME}")
    for task in tasks:
        print(f"{'Publish' if apply else 'Would publish'}: {task['name']}")
    print(f"{'Rename' if apply else 'Would rename'} existing task to: {HOTEL_NAME}")
    if apply:
        # Insert releases before their tasks and link them after all inserts succeed.
        for target, identifier, fields in documents:
            await target.update_one(
                {"_id": identifier}, {"$setOnInsert": {**fields, "createdAt": now}}, upsert=True,
            )
        hotel = await db.task.update_one(hotel_filter, {"$set": {"name": HOTEL_NAME}})
        if not hotel.matched_count:
            raise RuntimeError(f"Required Hotelkette task {HOTEL_TASK_ID} is missing.")
        result = await db.task_collections.update_one(
            {**collection_filter, "name": collection["name"], "taskIds": current_ids},
            {"$set": collection_fields},
        )
        if not result.matched_count:
            raise RuntimeError(f"Task collection {COLLECTION_ID} changed during migration.")
    return len(tasks) + 1
