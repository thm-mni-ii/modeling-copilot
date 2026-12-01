"""Seed the read-only system task collections in their intended task order; tasks stay unchanged."""

from modeling_api.db.client import db
from modeling_api.db.migrations import require_completed, run_migration
from modeling_api.db.migrations.resources import load_data
from modeling_api.db.migrations.versions.v00_initial_data.definitions import SYSTEM_OWNER_ID
from modeling_api.db.store import utcnow
from modeling_api.schemas.task_collections import TaskCollection

MIGRATION_ID = "27_task_collections"
PREREQUISITE = "26_epk_treasure_hunt"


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
    changed = 0
    for collection in load_data(MIGRATION_ID, "collections.json")["collections"]:
        fields = {"name": collection["name"], "ownerId": SYSTEM_OWNER_ID, "taskIds": collection["taskIds"]}
        TaskCollection.model_validate({"id": collection["id"], "createdAt": now, **fields})
        # Optional seed tasks may be missing in an existing database.
        present = {task["_id"] async for task in db.task.find({"_id": {"$in": fields["taskIds"]}}, {"_id": 1})}
        fields["taskIds"] = [task_id for task_id in fields["taskIds"] if task_id in present]
        if not fields["taskIds"]:
            continue
        print(f'{"Publish" if apply else "Would publish"}: {fields["name"]} ({len(fields["taskIds"])} tasks)')
        if apply:
            await db.task_collections.update_one(
                {"_id": collection["id"]}, {"$setOnInsert": {**fields, "createdAt": now}}, upsert=True,
            )
        changed += 1
    return changed
