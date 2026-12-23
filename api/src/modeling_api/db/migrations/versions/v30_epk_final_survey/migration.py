"""Complete the EPK learning path with its final questionnaire and publish it; runs, answers and other stations stay."""

from modeling_api.db.client import db
from modeling_api.db.migrations import require_completed, run_migration
from modeling_api.db.migrations.resources import load_data
from modeling_api.db.migrations.versions.v00_initial_data.initial_data import _seed_survey
from modeling_api.db.store import utcnow
from modeling_api.schemas.learning_paths import LearningPathStep
from modeling_api.schemas.surveys import Definition
from modeling_api.services.learning_path_store import step_document

MIGRATION_ID = "30_epk_final_survey"
PREREQUISITE = "29_epk_guided_first_model"
PATH_ID = "282770f3-f166-4119-a97c-a8df1346fae4"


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
    seed = load_data(MIGRATION_ID, "final_survey.json")
    survey = seed["survey"]
    definition = Definition.model_validate(survey["definition"]).model_dump(exclude_none=True)
    station = LearningPathStep.model_validate(seed["station"])
    station_id = str(station.id)
    if str(station.survey_id) != survey["id"]:
        raise RuntimeError("The final station must use the final questionnaire.")

    path = await db.learning_path_templates.find_one({"_id": PATH_ID})
    if not path or station_id in path["stepIds"]:
        print("The EPK learning path is missing or already contains the station; keeping it.")
        return 0
    print(f'{"Publish" if apply else "Would publish"}: {survey["title"]}')
    print(f'{"Append" if apply else "Would append"} station {station.title} to {path["title"]}')
    print(f'{"Publish" if apply else "Would publish"} learning path {path["title"]} (now: {path["status"]})')
    if not apply:
        return 2
    now = utcnow()
    await _seed_survey(survey["id"], survey["versionId"], survey["title"], definition, now)
    await db.learning_path_template_steps.update_one(
        {"_id": station_id},
        {"$setOnInsert": {**step_document(station, PATH_ID), "archivedAt": None, "createdAt": now, "updatedAt": now}},
        upsert=True,
    )
    # The path goes last: learners only see the path and the station once the questionnaire is published.
    result = await db.learning_path_templates.update_one(
        {"_id": PATH_ID, "revision": path["revision"]},
        {"$push": {"stepIds": station_id}, "$inc": {"revision": 1}, "$set": {"status": "published", "updatedAt": now}},
    )
    if not result.matched_count:
        raise RuntimeError("The EPK learning path changed during the migration. Run it again.")
    return 2
