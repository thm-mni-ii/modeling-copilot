"""Align questionnaire titles with their stations; IDs, releases, revisions and answers stay unchanged."""

from modeling_api.db.client import db
from modeling_api.db.migrations import require_completed, run_migration

MIGRATION_ID = "25_survey_titles"
PREREQUISITE = "24_remove_examples"
# Survey ID, seeded title, new title; the weekly completions 2 and 3 share one questionnaire
TITLES = (
    ("0e4e52a5-44d2-53b9-8ea9-c3dbec77a716",
     "Einstiegsfragebogen: Erfahrungen und Einschätzungen", "Erfahrung und Einschätzung Datenmodellierung"),
    ("7fdec40a-7ca0-5a36-8795-216b9ae735b3",
     "Hilfe bei Datenmodellierungsaufgaben", "Wochenabschluss 1"),
    ("5e1209c4-f518-55b4-8780-db07a28b41c8",
     "Abschluss: Studienteilnahme", "Wochenabschluss 2 und 3"),
)
# The entry station carries its questionnaire's new title
STATION_ID, STATION_OLD = "39342305-d6b1-5507-810f-65757947b67e", "Erfahrung und Einschätzung"


async def migrate(*, apply=False):
    await require_completed(PREREQUISITE)
    previous = await db.schema_migrations.find_one({"_id": MIGRATION_ID})
    if previous and previous.get("status") == "completed":
        print(f"{MIGRATION_ID} already completed; skipping.")
        return 0
    if not apply:
        return await rename(apply=False)
    return await run_migration(MIGRATION_ID, lambda: rename(apply=True))


async def rename(*, apply):
    count = 0
    for survey_id, old, new in TITLES:
        # Matching the seeded title keeps titles that an admin has changed
        for collection, key in ((db.surveys, "_id"), (db.survey_versions, "surveyId")):
            query = {key: survey_id, "title": old}
            matches = await collection.count_documents(query)
            print(f"{'Rename' if apply else 'Would rename'} {matches} {collection.name}: {old} -> {new}")
            if apply:
                await collection.update_many(query, {"$set": {"title": new}})
            count += matches

    query = {"_id": STATION_ID, "title": STATION_OLD}
    if await db.learning_path_template_steps.count_documents(query):
        new = TITLES[0][2]
        print(f"{'Rename' if apply else 'Would rename'} station: {STATION_OLD} -> {new}")
        if apply:
            await db.learning_path_template_steps.update_one(query, {"$set": {"title": new}})
        count += 1
    return count
