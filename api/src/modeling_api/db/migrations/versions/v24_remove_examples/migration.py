"""Remove the seeded example learning paths and questionnaires; used content is kept."""

from modeling_api.db.client import db
from modeling_api.db.migrations import BASELINE_ID, require_completed, run_migration
from modeling_api.db.migrations.resources import load_data
from modeling_api.db.migrations.versions.v00_initial_data.definitions import ENTRY_LEARNING_PATH_ID

MIGRATION_ID = "24_remove_examples"
PREREQUISITE = "23_epk"


async def migrate(*, apply=False):
    await require_completed(PREREQUISITE)
    previous = await db.schema_migrations.find_one({"_id": MIGRATION_ID})
    if previous and previous.get("status") == "completed":
        print(f"{MIGRATION_ID} already completed; skipping.")
        return 0
    if not apply:
        return await remove(apply=False)
    return await run_migration(MIGRATION_ID, lambda: remove(apply=True))


async def remove(*, apply):
    count = 0
    removed_paths = []
    for seed in load_data(BASELINE_ID, "learning_paths.json")["templates"]:
        path_id = seed["id"]
        if path_id == ENTRY_LEARNING_PATH_ID:
            continue
        path = await db.learning_path_templates.find_one({"_id": path_id})
        if path and (path["status"] != "hidden" or await db.learning_path_runs.find_one({"templateId": path_id})):
            print(f"{path['title']} is visible or has runs; keeping the learning path.")
            continue
        removed_paths.append(path_id)
        if path:
            count += 1
            print(f"{'Delete' if apply else 'Would delete'}: learning path {path['title']}")
        if apply:
            # Stations go last, so an interrupted run still finds and removes them on retry
            if path:
                result = await db.learning_path_templates.delete_one(
                    {"_id": path_id, "revision": path["revision"], "status": "hidden"})
                if not result.deleted_count:
                    raise RuntimeError("Learning path changed during migration; retry with path writes stopped.")
            await db.learning_path_template_steps.delete_many({"templateId": path_id})

    for seed in load_data(BASELINE_ID, "example_surveys.json")["surveys"]:
        survey_id = seed["id"]
        survey = await db.surveys.find_one({"_id": survey_id})
        if await survey_in_use(survey_id, removed_paths):
            print(f"{seed['title']} is in use or has responses; keeping the questionnaire.")
            continue
        if survey:
            count += 1
            print(f"{'Delete' if apply else 'Would delete'}: questionnaire {survey['title']}")
        if apply:
            await db.surveys.delete_one({"_id": survey_id})
            await db.survey_versions.delete_many({"surveyId": survey_id})
    return count


async def survey_in_use(survey_id, removed_paths):
    versions = [version["_id"] async for version in db.survey_versions.find({"surveyId": survey_id}, {"_id": 1})]
    return bool(
        await db.survey_sessions.find_one({"releaseId": {"$in": versions}})
        or await db.learning_path_pulse_events.find_one({"surveyId": survey_id})
        or await db.learning_path_template_steps.find_one({
            "templateId": {"$nin": removed_paths},
            "$or": [{field: survey_id} for field in
                    ("survey.surveyId", "task.beforeSurveyId", "task.afterSurveyId")],
        })
        or await db.learning_path_templates.find_one({
            "_id": {"$nin": removed_paths},
            "$or": [{field: survey_id} for field in (
                "pulseSurveys.surveyIds", "helpRequests.topicSurveyId",
                "helpRequests.reflectionSurveyId", "helpRequests.actionSurveyId")],
        })
    )
