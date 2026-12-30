"""Declare associations without a direction as undirected in every stored language version."""

from copy import deepcopy

from modeling_api.db.client import db
from modeling_api.db.migrations import require_completed, run_migration

MIGRATION_ID = "32_undirected_connections"
PREREQUISITE = "31_task_variants"
# Which end was drawn first says nothing for these; learners were told that a correct line points the wrong way.
UNDIRECTED = {"uml-association", "erm-association", "erm-attribute-link"}


async def migrate(*, apply=False):
    await require_completed(PREREQUISITE)
    previous = await db.schema_migrations.find_one({"_id": MIGRATION_ID})
    if previous and previous.get("status") == "completed":
        print(f"{MIGRATION_ID} already completed; skipping.")
        return 0
    if not apply:
        return await migrate_versions(apply=False)
    return await run_migration(MIGRATION_ID, lambda: migrate_versions(apply=True))


def undirected(data):
    """Changed language data, or None. An explicit setting of an administrator stays."""
    found = {row["type"] for row in data.get("connections", []) if row.get("type") in UNDIRECTED and "undirected" not in row}
    if not found:
        return None
    result = deepcopy(data)
    for row in result["connections"]:
        if row.get("type") in found:
            row["undirected"] = True
    for syntax in result.get("syntax", []):
        relations = (syntax.get("config") or {}).get("relations") or []
        by_ends = {(row["sourceType"], row["targetType"]): row for row in relations}
        for row in relations:
            types = sorted(found & {*row["refinement"].get("connectionTypes", [])})
            reverse = by_ends.get((row["targetType"], row["sourceType"]))
            # A line that is allowed one way cannot be forbidden the other way once it has no direction.
            if row["state"] == "allowed" and types and reverse and reverse["state"] == "forbidden":
                reverse["state"] = "allowed"
                reverse["refinement"] = {**reverse["refinement"], "connectionTypes": types}
    return result


async def migrate_versions(*, apply):
    changed = 0
    async for version in db.language_versions.find({"data.connections.type": {"$in": sorted(UNDIRECTED)}}):
        data = undirected(version["data"])
        if data is None:
            continue
        print(f'{"Update" if apply else "Would update"}: language version {version["_id"]}')
        if apply:
            result = await db.language_versions.update_one(
                {"_id": version["_id"], "data": version["data"]},
                {"$set": {"data.connections": data["connections"], **({"data.syntax": data["syntax"]} if "syntax" in data else {})}},
            )
            if not result.matched_count:
                raise RuntimeError(f'Language version {version["_id"]} changed during migration; stop language writes before retrying.')
        changed += 1
    return changed
