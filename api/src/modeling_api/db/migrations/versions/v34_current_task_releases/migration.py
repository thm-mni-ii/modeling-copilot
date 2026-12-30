"""Stations start with the current release of their task from now on; begun work keeps the one it started with."""

from modeling_api.db.client import db
from modeling_api.db.migrations import require_completed, run_migration
from modeling_api.db.store import utcnow
from modeling_api.services.task_publishing import station_problem

MIGRATION_ID = "34_current_task_releases"
PREREQUISITE = "33_start_model_examples"


async def migrate(*, apply=False):
    await require_completed(PREREQUISITE)
    previous = await db.schema_migrations.find_one({"_id": MIGRATION_ID})
    if previous and previous.get("status") == "completed":
        print(f"{MIGRATION_ID} already completed; skipping.")
        return 0
    if not apply:
        return await move_stations(apply=False)
    return await run_migration(MIGRATION_ID, lambda: move_stations(apply=True))


async def move_stations(*, apply):
    changed = 0
    async for step in db.learning_path_template_steps.find({"kind": "task", "archivedAt": None}):
        task = await db.task.find_one({"_id": step["task"]["taskId"]})
        if not task or not task.get("latestReleaseId") or task["latestReleaseId"] == step["task"]["releaseId"]:
            continue
        release = await db.task_version.find_one({"_id": task["latestReleaseId"]})
        if problem := station_problem(step["task"], release):
            print(f'Keep the release of station {step["_id"]}: it {problem}.')
            continue
        print(f'{"Move" if apply else "Would move"} station {step["_id"]} ({step["title"]}) to release {release["versionNumber"]}')
        if apply:
            result = await db.learning_path_template_steps.update_one(
                {"_id": step["_id"], "task": step["task"]}, {"$set": {"task.releaseId": release["_id"], "updatedAt": utcnow()}})
            if not result.matched_count:
                raise RuntimeError(f'Station {step["_id"]} changed during the migration. Run it again.')
        changed += 1
    return changed
