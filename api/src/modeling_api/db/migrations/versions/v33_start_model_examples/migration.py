"""Publish variants with a start model for one EPK and one UML task; stations and opened models keep their release."""

import json

from lxml import etree

from modeling_api.db.client import db
from modeling_api.db.migrations import require_completed, run_migration
from modeling_api.db.migrations.resources import load_data
from modeling_api.db.store import next_version_number, utcnow
from modeling_api.schemas.guides import BASE_CELLS, TaskVariant, parse_reference
from modeling_api.schemas.tasks import TaskVersion
from modeling_api.services.task_variants import check_release, contents

MIGRATION_ID = "33_start_model_examples"
PREREQUISITE = "32_undirected_connections"


async def migrate(*, apply=False):
    await require_completed(PREREQUISITE)
    previous = await db.schema_migrations.find_one({"_id": MIGRATION_ID})
    if previous and previous.get("status") == "completed":
        print(f"{MIGRATION_ID} already completed; skipping.")
        return 0
    if not apply:
        return await publish(apply=False)
    return await run_migration(MIGRATION_ID, lambda: publish(apply=True))


def start_xml(solution, start):
    """The complete solution without some objects and with some of them in an older or wrong state."""
    root = parse_reference(solution)
    without = {*start.get("without", [])}
    for cell in list(root.iter("Cell")):
        if {cell.get("id"), cell.get("parent"), cell.get("source"), cell.get("target")} & without:
            cell.getparent().remove(cell)
    cells = {cell.get("id"): cell for cell in root.iter("Cell")}
    for identity, change in start.get("change", {}).items():
        cell = cells[identity]
        cell.attrib.update(change.get("cell", {}))
        cell.find("Geometry").attrib.update(change.get("geometry", {}))
        for name, attributes in change.get("objects", {}).items():
            cell.find(f"Object[@as='{name}']").attrib.update(attributes)
        if cell.get("diagramElementType") and "value" in change.get("cell", {}):
            cell.find("Object[@as='diagramAttributes']").set("label", cell.get("value"))
    return etree.tostring(root, encoding="unicode")


def build_variant(source, solution, base):
    """`text.replace` swaps one passage of the complete task text; a variant never repeats the rest."""
    text, everything = source["text"], [identity for identity in contents(solution) if identity not in BASE_CELLS]
    if "replace" in text:
        if base.count(text["replace"]) != 1:
            raise RuntimeError("The task text no longer contains the expected passage.")
        text = {"html": base.replace(text["replace"], text["with"])}
    steps = [{"trigger": "auto", "validation": source["validation"], **{key: value for key, value in step.items() if key != "without"},
              "cells": [{"cellId": identity} for identity in everything if identity not in step.get("without", [])]}
             for step in source["steps"]]
    return TaskVariant.model_validate({
        "id": source["id"], "name": source["name"], "learningGoal": source["learningGoal"], "contentHtml": text["html"],
        "startModel": {"xml": start_xml(solution, source["start"]), "protected": source["start"].get("protected", False)},
        "referenceXml": solution, "steps": steps,
    })


async def publish(*, apply):
    changed = 0
    for source in load_data(MIGRATION_ID, "variants.json")["tasks"]:
        changed += await publish_task(source, apply=apply)
    return changed


async def publish_task(source, *, apply):
    task_id, previous_id, release_id = source["taskId"], source["previousReleaseId"], source["releaseId"]
    task = await db.task.find_one({"_id": task_id})
    previous = await db.task_version.find_one({"_id": previous_id, "taskId": task_id, "kind": "release"})
    # Content an admin has changed since stays; an interrupted run may already have published the release.
    if not task or not previous or {task["latestVersionId"], task["latestReleaseId"]} - {previous_id, release_id}:
        print(f'{source["title"]} is missing or was changed; keeping it.')
        return 0
    if task["latestReleaseId"] == release_id:
        return 0
    solution = previous["data"]["sampleSolutions"][0]
    model = await db.model_versions.find_one({"_id": solution["versionId"], "modelId": solution["modelId"]})
    if not model:
        raise RuntimeError(f'The sample solution of {source["title"]} is missing.')
    variants = [build_variant(row, model["data"]["xml"], previous["data"]["contentHtml"]) for row in source["variants"]]
    for variant in variants:
        check_release(variant, [model["data"]["xml"]])
    now = utcnow()
    release = {
        **{key: value for key, value in previous.items() if key not in {"_id", "createdAt"}},
        "versionNumber": next_version_number(previous["versionNumber"], "release"),
        "releaseName": source["releaseName"],
        "data": {**previous["data"], "variants": [*previous["data"].get("variants", []),
                                                  *(json.loads(variant.model_dump_json(by_alias=True)) for variant in variants)]},
    }
    TaskVersion.model_validate({"id": release_id, "createdAt": now, **release})
    print(f'{"Publish" if apply else "Would publish"}: {task["name"]} {release["versionNumber"]} with {len(variants)} more variants')
    if not apply:
        return 1
    await db.task_version.update_one({"_id": release_id}, {"$setOnInsert": {**release, "createdAt": now}}, upsert=True)
    result = await db.task.update_one(
        {"_id": task_id, "latestVersionId": task["latestVersionId"], "latestReleaseId": task["latestReleaseId"]},
        {"$set": {"latestVersionId": release_id, "latestReleaseId": release_id}},
    )
    if not result.matched_count:
        raise RuntimeError(f'{source["title"]} changed during the migration. Run it again.')
    return 1
