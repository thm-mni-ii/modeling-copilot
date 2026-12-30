"""Variants of a task: what a start model gives, what a step still asks for and what an evaluation compares with.

Pure functions over the stored JSON and model XML. The complete solution, the start model and the steps name the
same element with the same cell id; roles are always derived from that and never stored.
"""

import re
from copy import deepcopy
from typing import NamedTuple

from lxml import etree

from modeling_api.core.errors import ApiError, not_found
from modeling_api.schemas.guides import BASE_CELLS, GuideStep, TaskVariant, parse_reference
from modeling_api.services.xml_patches import validate_model_xml

# Inline formatting of the editor (same tags as clean_label of the workflow services); never label text.
FORMATTING_TAG = re.compile(r"</?(?:b|strong|i|em|u|br|div)\s*/?>", re.IGNORECASE)

# The root, the modeling layer and the feedback layer.
BLANK_MODEL = '<GraphDataModel><root><Cell id="0"><Object as="style"/></Cell><Cell id="1" parent="0"><Object as="style"/></Cell><Cell id="2" parent="0"><Object as="style"/></Cell></root></GraphDataModel>'


class Content(NamedTuple):
    """Everything a learner can change about an object except its layout."""

    type: str
    label: str
    owner: str | None
    ends: tuple[str | None, str | None] | None
    parts: tuple[str, ...]


class StartRoles(NamedTuple):
    """How one step sees the objects of the start model, by cell id."""

    kept: set[str]
    later: set[str]
    surplus: set[str]


def label_of(cell):
    return " ".join(FORMATTING_TAG.sub(" ", cell.get("value") or "").split())


def is_element(cell):
    return bool(cell.get("connectionId") or cell.get("diagramElementType"))


def contents(xml) -> dict[str, Content]:
    root = parse_reference(xml) if isinstance(xml, str) else xml
    cells = {cell.get("id"): cell for cell in root.iter("Cell")}
    parts: dict[str, list[str]] = {}
    for cell in cells.values():
        # The labels of a connection are cells of their own.
        if not is_element(cell) and cell.get("parent") in cells and label_of(cell):
            parts.setdefault(cell.get("parent"), []).append(label_of(cell))
    return {identity: Content(
        cell.get("connectionId") or cell.get("diagramElementType"), label_of(cell),
        None if cell.get("parent") in BASE_CELLS else cell.get("parent"),
        (cell.get("source"), cell.get("target")) if cell.get("connectionId") else None,
        tuple(sorted(parts.get(identity, []))),
    ) for identity, cell in cells.items() if is_element(cell)}


def find(data, variant_id) -> TaskVariant | None:
    """The variant a model or station names; None stands for the complete task."""
    if variant_id is None:
        return None
    variant = next((row for row in data.get("variants") or [] if row["id"] == variant_id), None)
    if variant is None:
        raise not_found()
    return TaskVariant.model_validate(variant)


def data_for(data, variant_id):
    """Task data as the learner of a variant sees it: its own text, and never the other variants."""
    variant = find(data, variant_id)
    result = {key: value for key, value in data.items() if key != "variants"}
    if variant and variant.content_html is not None:
        result.pop("contentDocument", None)
        result["contentHtml"] = variant.content_html
    return result


def checked_steps(variant: TaskVariant) -> list[GuideStep]:
    return [step for step in variant.steps if step.trigger == "auto"]


def cell_ids(step: GuideStep) -> set[str]:
    return {cell.cell_id for cell in step.cells}


def roles(start: dict[str, Content], goal: dict[str, Content], step: GuideStep, following: list[GuideStep]) -> StartRoles:
    """`following` are the checked steps after `step`: what only they change is none of this step's business."""
    now, after = cell_ids(step), [cell_ids(row) for row in following]
    same = {identity for identity, content in start.items() if goal.get(identity) == content}
    kept = {identity for identity in same & now if all(identity in ids for ids in after)}
    later = {identity for identity in start.keys() - kept if (identity in same & now if identity in now else any(identity in ids for ids in after))}
    return StartRoles(kept, later, start.keys() - kept - later - now)


def step_roles(variant: TaskVariant, step: GuideStep) -> StartRoles:
    if variant.start_model is None:
        return StartRoles(set(), set(), set())
    steps = checked_steps(variant)
    position = next(index for index, row in enumerate(steps) if row.id == step.id)
    return roles(contents(variant.start_model.xml), contents(variant.reference_xml), step, steps[position + 1:])


def open_changes(variant: TaskVariant, step: GuideStep) -> int:
    """How many objects have to differ from the start model at least before this step can be solved."""
    found = step_roles(variant, step)
    return len(cell_ids(step) - found.kept - found.later) + len(found.surplus)


def cut(xml, keep):
    """The part of a model with these elements; the labels of a connection stay with it."""
    root = parse_reference(xml)
    keep = {*BASE_CELLS, *keep}
    cells = list(root.iter("Cell"))
    for cell in cells:
        if not is_element(cell) and cell.get("parent") in keep - {*BASE_CELLS}:
            keep.add(cell.get("id"))
    for cell in cells:
        if cell.get("id") not in keep:
            cell.getparent().remove(cell)
    return root


def step_reference(variant: TaskVariant, step: GuideStep) -> str:
    """What this step expects, plus given objects of later steps as context for the comparison."""
    root = cut(variant.reference_xml, cell_ids(step))
    later = step_roles(variant, step).later - cell_ids(step)
    if later:
        present = {cell.get("id") for cell in root.iter("Cell")} | later
        start = contents(variant.start_model.xml)

        def complete(identity):
            content = start[identity]
            needed = {*(content.ends or ()), content.owner} - {None}
            return needed <= present

        while dangling := {identity for identity in later if not complete(identity)}:
            later -= dangling
            present -= dangling
        parent = next(root.iter("Cell")).getparent()
        known = {cell.get("id") for cell in root.iter("Cell")}
        for cell in list(cut(variant.start_model.xml, later).iter("Cell")):
            if cell.get("id") not in known:
                parent.append(cell)
    return etree.tostring(root, encoding="unicode")


def start_check(variant: TaskVariant, step: GuideStep):
    """`guideCheck.start` of the pirate-guide workflow; None for a blank canvas."""
    if variant.start_model is None:
        return None
    start, goals = contents(variant.start_model.xml), cell_ids(step)
    found = step_roles(variant, step)
    present = contents(step_reference(variant, step))
    return {
        "given": sorted(start), "kept": sorted(found.kept),
        # A later object that is listed now still has to be recognized, but no longer counts as a goal.
        "later": sorted(found.later),
        "labels": {identity: start[identity].label for identity in sorted((goals - found.kept - found.later) & start.keys() | found.surplus)
                   if start[identity].ends is None and (identity not in goals or start[identity].label != present[identity].label)},
    }


def evaluation_input(data, variant_id, references, submission):
    """(task data, references, given) of an evaluation; `given` is empty for a blank canvas.

    A variant that stops before the complete solution is compared with its own last checked step. The step takes
    the identity of the first sample solution: both share their cell ids, so glossary decisions still apply.
    """
    variant, task = find(data, variant_id), data_for(data, variant_id)
    if variant is None:
        return task, references, {}
    steps = checked_steps(variant)
    if steps and references:
        target = etree.tostring(cut(variant.reference_xml, cell_ids(steps[-1])), encoding="unicode")
        if all(contents(reference["data"]["xml"]) != contents(target) for reference in references):
            references = [{**references[0], "data": {**references[0]["data"], "xml": target}}]
            task["sampleSolutions"] = [{key: references[0][key] for key in ("modelId", "versionId")}]
    if variant.start_model is None:
        return task, references, {}
    start, drawn, given = contents(variant.start_model.xml), contents(submission["data"]["xml"]), {}
    for index, reference in enumerate(references, start=1):
        goal = contents(reference["data"]["xml"])
        # A second solution drawn from scratch has ids of its own and says nothing about the start model.
        if not start.keys() & goal.keys():
            continue
        untouched = {identity for identity, content in start.items() if drawn.get(identity) == content}
        same = {identity for identity, content in start.items() if goal.get(identity) == content}
        surplus = start.keys() - goal.keys()
        given[f"reference_{index}"] = {
            "given": sorted(start), "kept": sorted(untouched & same), "stale": sorted(untouched - same),
            # Connections of a surplus element disappear with it.
            "surplus": sorted(identity for identity in surplus if not {*(start[identity].ends or ())} & surplus),
        }
    return task, references, given


def frozen_glossaries_for(glossaries, references):
    """Drop decisions about elements that the compared reference does not contain."""
    result = {}
    for index, reference in enumerate(references, start=1):
        glossary = glossaries.get(f"reference_{index}")
        if not glossary:
            continue
        known = {cell.get("id") for cell in parse_reference(reference["data"]["xml"]).iter("Cell")}
        entries = [entry for entry in glossary["entries"] if entry["referenceElementId"] in known]
        if entries:
            result[f"reference_{index}"] = {**glossary, "entries": entries}
    return result


def check_release(variant: TaskVariant, solutions: list[str]) -> None:
    """Reject variants that cannot work for learners; drafts may still be incomplete."""

    def reject(code, message):
        raise ApiError(422, code, f"Variant '{variant.name}': {message}")

    steps = checked_steps(variant)
    # Another wording alone asks for no more than the task itself.
    if variant.start_model is None:
        return
    if not variant.steps and not solutions:
        reject("VARIANT_WITHOUT_GOAL", "a start model without steps needs the complete sample solution of the task.")
    start = contents(variant.start_model.xml)
    if not start:
        reject("VARIANT_START_EMPTY", "the start model is empty.")
    if steps:
        goal = contents(cut(variant.reference_xml, cell_ids(steps[-1])))
        if not open_changes(variant, steps[0]):
            reject("VARIANT_ALREADY_SOLVED", "the start model already fulfils the first checked step.")
    else:
        goals = [contents(xml) for xml in solutions]
        goal = next((row for row in goals if row.keys() & start.keys()), None)
        if goal is None:
            reject("VARIANT_START_UNRELATED", "the start model shares no element with the sample solution.")
        if goal == start:
            reject("VARIANT_ALREADY_SOLVED", "the start model already is the sample solution.")
    if variant.start_model.protected and any(goal.get(identity) != content for identity, content in start.items()):
        reject("VARIANT_PROTECTED_CHANGES", "given elements are protected, but learners would have to change them.")


def check_draft(variant: TaskVariant) -> None:
    if variant.start_model is not None:
        validate_model_xml(variant.start_model.xml)


def migrated(guide):
    """The variant that replaces the former single guide of a task version."""
    return {
        "id": "guided", "name": "Guided steps", "learningGoal": "", "contentHtml": None, "startModel": None,
        # The steps quote the text themselves.
        "showText": False,
        **deepcopy(guide), "steps": [{"feedback": "full", **deepcopy(step)} for step in guide["steps"]],
    }
