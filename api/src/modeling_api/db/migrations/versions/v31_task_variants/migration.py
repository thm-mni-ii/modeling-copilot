"""Turn the single guide of a task version into its first variant; stations and models keep working on it."""

from modeling_api.db.client import db
from modeling_api.db.migrations import require_completed, run_migration
from modeling_api.db.store import utcnow
from modeling_api.schemas.guides import TaskVariant
from modeling_api.services.task_variants import migrated

MIGRATION_ID = "31_task_variants"
PREREQUISITE = "30_epk_final_survey"
VARIANT_ID = "guided"


async def migrate(*, apply=False):
    await require_completed(PREREQUISITE)
    previous = await db.schema_migrations.find_one({"_id": MIGRATION_ID})
    if previous and previous.get("status") == "completed":
        print(f"{MIGRATION_ID} already completed; skipping.")
        return 0
    if not apply:
        return await convert(apply=False)
    return await run_migration(MIGRATION_ID, lambda: convert(apply=True))


async def convert(*, apply):
    changed = 0
    # Checkpoints and historical releases included: opened models keep the release they started with.
    guided = set(await db.task_version.distinct("_id", {"data.variants.id": VARIANT_ID}))
    async for version in db.task_version.find({"data.guide": {"$exists": True}}):
        guide = version["data"]["guide"]
        variants = [migrated(guide)] if guide else []
        for variant in variants:
            TaskVariant.model_validate(variant)
            guided.add(version["_id"])
        print(f'{"Convert" if apply else "Would convert"}: task version {version["_id"]} ({len(variants)} variant)')
        if apply:
            result = await db.task_version.update_one(
                {"_id": version["_id"], "data.guide": guide},
                {"$set": {"data.variants": variants}, "$unset": {"data.guide": ""}},
            )
            if not result.matched_count:
                raise RuntimeError(f'Task version {version["_id"]} changed during the migration. Run it again.')
        changed += 1

    stations = [row async for row in db.learning_path_template_steps.find(
        {"task.releaseId": {"$in": sorted(guided)}, "task.variantId": {"$exists": False}})]
    if stations:
        print(f'{"Update" if apply else "Would update"}: {len(stations)} stations with guided steps')
    if apply and stations:
        now = utcnow()
        # An editor that is still open must reload; it would save the stations without their variant.
        await db.learning_path_templates.update_many(
            {"_id": {"$in": sorted({row["templateId"] for row in stations})}}, {"$inc": {"revision": 1}, "$set": {"updatedAt": now}})
        await db.learning_path_template_steps.update_many(
            {"_id": {"$in": [row["_id"] for row in stations]}, "task.variantId": {"$exists": False}},
            {"$set": {"task.variantId": VARIANT_ID, "updatedAt": now}})
    changed += len(stations)

    # Only models of a learning path were guided; models from the catalog show the complete task.
    path_models = await db.learning_path_run_steps.distinct("modelId", {"modelId": {"$ne": None}})
    models = {"_id": {"$in": path_models}, "taskVersion.versionId": {"$in": sorted(guided)}, "taskVariantId": {"$exists": False}}
    count = await db.models.count_documents(models)
    if count:
        print(f'{"Update" if apply else "Would update"}: {count} models in guided stations')
        if apply:
            await db.models.update_many(models, {"$set": {"taskVariantId": VARIANT_ID}})
    return changed + count
