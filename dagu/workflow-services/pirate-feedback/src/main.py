#!/usr/bin/env python3
"""Turn the analysis of one guided step into the pirate's short answer.

Replaces feedback-generation in the pirate-guide workflow. It only reads identities and facts of the
analytical feedback and never decides them. Reference labels never leave this service: texts name
elements of the submission, element types and counts only.
"""

import os
from pathlib import Path
import sys

from analysis_contract import SCHEMA, clean_label, content_hash, read_analysis, read_comparison, require
import workflow_io
from workflow_io import Workspace, workspace, write_output

SERVICE = "pirate-feedback"
VERSION = "1.0.1"
KINDS = ("modelElement", "connection")
# Own properties of a recognized object; differences elsewhere belong to other goals.
LOCAL_FACTS = ("type.", "connection.source", "connection.target", "connection.direction")


def guide_check(bundle: dict) -> dict:
    check = bundle.get("guideCheck")
    require(isinstance(check, dict) and set(check) == {"stepId", "cells", "allowExtras", "previousIssues"},
            "guideCheck requires exactly stepId, cells, allowExtras and previousIssues")
    require(isinstance(check["stepId"], str) and check["stepId"], "guideCheck.stepId must be a non-empty string")
    require(isinstance(check["cells"], list) and all(
        isinstance(cell, dict) and set(cell) == {"cellId", "anyLabel"} and isinstance(cell["cellId"], str)
        and type(cell["anyLabel"]) is bool for cell in check["cells"]), "guideCheck.cells is invalid")
    require(type(check["allowExtras"]) is bool, "guideCheck.allowExtras must be a boolean")
    require(isinstance(check["previousIssues"], list) and len(check["previousIssues"]) <= 50
            and all(isinstance(key, str) for key in check["previousIssues"]), "guideCheck.previousIssues must be a list of strings")
    return check


class Canvas:
    """One parsed model: its elements and connections with their ends."""

    def __init__(self, store: Workspace, key: str, languages: list[dict]):
        graph = store.read(f"graphs/{key}.json")["result"]["graph"]
        self.nodes = {node["id"]: node for node in graph["nodes"] if node.get("kind") in KINDS}
        self.ends = {}
        for row in graph["edges"]:
            if row.get("kind") == "endpoint":
                # Endpoint rows follow the flow: element -> connection (source), connection -> element (target).
                connection, element = (row["target"], row["source"]) if row.get("role") == "source" else (row["source"], row["target"])
                self.ends.setdefault(connection, {})[row.get("role")] = element
        self.type_names = {item["type"]: item.get("defaultLabel") or item.get("label") or item["type"]
                           for language in languages
                           for item in [*language["data"].get("elements", []), *language["data"].get("connections", [])]
                           if isinstance(item, dict) and item.get("type")}

    def label(self, identity: str) -> str:
        return clean_label(self.nodes[identity].get("label") or "").strip()

    def type_name(self, identity: str) -> str:
        native = self.nodes[identity].get("type")
        name = self.type_names.get(native, native or "Element")
        # Connectors are drawn as a symbol; "XOR" reads better in a sentence than "×".
        return name if any(char.isalpha() for char in name) else native.rsplit("-", 1)[-1].upper()

    def is_connection(self, identity: str) -> bool:
        return self.nodes[identity]["kind"] == "connection"

    def unnamed(self, identity: str) -> bool:
        """Still carries the label it was dropped with."""
        native = self.nodes[identity].get("type")
        return self.label(identity) in ("", self.type_names.get(native, native))

    def name(self, identity: str) -> str:
        """Submission wording; an arrow reads "Pfeil von A nach B" and fits after an article."""
        if self.is_connection(identity):
            ends = self.ends.get(identity, {})
            return (f"Pfeil von {self.name(ends['source'])} nach {self.name(ends['target'])}"
                    if ends.keys() >= {"source", "target"} and all(end in self.nodes for end in ends.values()) else "lose Pfeil")
        label = self.label(identity)
        return f"„{label if any(char.isalnum() for char in label) else self.type_name(identity)}“"


def states(analysis: dict, submission: Canvas, reference: Canvas, check: dict) -> tuple[dict, dict, set]:
    """State per goal cell, the submission object behind it and the unmatched submission objects."""
    identities = {row["referenceId"]: row for row in analysis["annotations"]
                  if row.get("referenceId") in reference.nodes and row["target"]["id"] in submission.nodes and row.get("identity")}
    proven = {ref: row["target"]["id"] for ref, row in identities.items() if row["identity"]["status"] == "uniquely_supported"}
    free = set(submission.nodes) - set(proven.values())
    result, partners = {}, dict(proven)
    for cell in check["cells"]:
        ref = cell["cellId"]
        require(ref in reference.nodes, "a goal cell is missing from the step model")
        if ref in proven:
            wrong = any(fact["status"] == "violated" and fact["code"].startswith(LOCAL_FACTS) for fact in identities[ref]["facts"])
            result[ref] = "differs" if wrong else "met"
            continue
        node = reference.nodes[ref]
        partner = next((key for key in sorted(free) if submission.nodes[key].get("type") == node.get("type")), None) if cell["anyLabel"] else None
        if partner:
            free.discard(partner)
            partners[ref] = partner
        result[ref] = "met" if partner else "unsure" if ref in identities else "open"
    # A connection is as good as its ends: free-label goals are matched here, not by the matcher.
    for ref in [ref for ref, state in result.items() if state in ("open", "unsure") and reference.is_connection(ref)]:
        ends = {role: partners.get(end) for role, end in reference.ends.get(ref, {}).items()}
        same = next((key for key in sorted(free) if submission.is_connection(key) and submission.ends.get(key) == ends
                     and submission.nodes[key].get("type") == reference.nodes[ref].get("type")), None) if all(ends.values()) else None
        if same:
            free.discard(same)
            partners[ref], result[ref] = same, "met"
    return result, partners, free


def findings(result: dict, partners: dict, free: set, submission: Canvas, reference: Canvas, allow_extras: bool) -> list[dict]:
    """Most useful observation first; an empty list means nothing is wrong, only unfinished."""
    found = []

    def add(key, text, cells):
        found.append({"issueKey": key, "text": text, "cellIds": cells})

    for ref in (ref for ref, state in result.items() if state == "differs"):
        cell = partners[ref]
        if submission.is_connection(cell):
            add("connection:differs", f"Der {submission.name(cell)} stimmt noch nicht ganz. Passen Start, Ziel und Richtung?", [cell])
        else:
            add(f"type:{submission.nodes[cell].get('type')}", f"{submission.name(cell)} ist da, aber passt der Elementtyp „{submission.type_name(cell)}“ hier wirklich?", [cell])
    opened = [ref for ref, state in result.items() if state in ("open", "unsure")]
    proven = set(partners.values())
    goals = {(partners.get(ends.get("source")), partners.get(ends.get("target")))
             for ref in result if reference.is_connection(ref) for ends in [reference.ends.get(ref, {})]}
    open_types = {reference.nodes[ref].get("type") for ref in opened if not reference.is_connection(ref)}
    for cell in sorted(free):
        if submission.is_connection(cell):
            ends = submission.ends.get(cell, {})
            source, target = ends.get("source"), ends.get("target")
            if not source or not target:
                add("connection:loose", "Ein Pfeil hängt noch lose. Zieh beide Enden auf ein Element.", [cell])
            elif {source, target} <= proven and (source, target) not in goals and any(reference.is_connection(ref) for ref in opened):
                reversed_goal = (target, source) in goals
                add("connection:reversed" if reversed_goal else "connection:other",
                    f"Der {submission.name(cell)} zeigt in die falsche Richtung." if reversed_goal
                    else f"Der {submission.name(cell)} gehört hier nicht hin.", [cell])
        elif submission.nodes[cell].get("type") in open_types and not submission.unnamed(cell):
            add("label", f"{submission.name(cell)} kann ich noch nicht zuordnen. Passt die Beschriftung?", [cell])
    if not allow_extras and not opened and not found and free:
        cells = sorted(free)
        add("extra", f"Fast! Eins ist noch zu viel auf der Karte: {'der ' if submission.is_connection(cells[0]) else ''}{submission.name(cells[0])}.", cells)
    return found


def missing_text(result: dict, partners: dict, free: set, submission: Canvas, reference: Canvas) -> tuple[str, str, list]:
    """The next open thing, by type only."""
    opened = [ref for ref, state in result.items() if state != "met"]
    elements = [ref for ref in opened if not reference.is_connection(ref)]
    if elements:
        native = reference.nodes[elements[0]].get("type")
        name = reference.type_name(elements[0])
        waiting = [cell for cell in sorted(free) if submission.nodes[cell].get("type") == native and submission.unnamed(cell)]
        if waiting and not reference.unnamed(elements[0]):
            return "rename", f"Gib deinem neuen Element „{name}“ noch seinen Namen: Doppelklick darauf und tippen.", waiting[:1]
        if any(result[ref] == "unsure" for ref in elements):
            return "unsure", f"Beim Element „{name}“ bin ich mir noch nicht sicher. Ist es doppelt oder noch nicht verbunden?", []
        return f"missing:{native}", f"Es fehlt noch ein Element: „{name}“.", []
    return "missing:connection", "Es fehlt noch ein Pfeil." if len(opened) == 1 else f"Es fehlen noch {len(opened)} Pfeile.", []


def build(analysis: dict, submission: Canvas, reference: Canvas, check: dict) -> dict:
    result, partners, free = states(analysis, submission, reference, check)
    found = findings(result, partners, free, submission, reference, check["allowExtras"])
    complete = all(state == "met" for state in result.values())
    # Surplus objects only matter for steps that ask for an exact model.
    if complete and not found:
        verdict, message, cells = "done", None, []
    elif found:
        verdict = "attention"
        message, cells = {"tone": "attention", "text": found[0]["text"], "issueKey": found[0]["issueKey"]}, found[0]["cellIds"]
    else:
        key, text, cells = missing_text(result, partners, free, submission, reference)
        verdict = "unclear" if key == "unsure" else "progress"
        message = {"tone": "note", "text": text, "issueKey": key}
    return {"schema": "pirate-feedback/v1", "stepId": check["stepId"], "verdict": verdict,
            "met": sum(state == "met" for state in result.values()), "expected": len(result), "message": message,
            "focus": {"cellIds": cells},
            "next": "advance" if verdict == "done" else
                    "offer_hint" if message and message["issueKey"] in check["previousIssues"] else "wait"}


def run(store: Workspace, reference_key: str, analysis_path: str | None) -> dict:
    require(analysis_path is not None, "analytical feedback path is required")
    bundle = store.snapshot()
    check = guide_check(bundle)
    comparison = read_comparison(store, reference_key)
    analysis = read_analysis(store, analysis_path, reference_key, comparison)
    require(analysis["schema"] == SCHEMA, "pirate feedback requires the current analysis schema")
    result = build(analysis, Canvas(store, "submission", bundle["languages"]), Canvas(store, reference_key, bundle["languages"]), check)
    resources = {"src/main.py": Path(__file__), "src/workflow_io.py": Path(workflow_io.__file__),
                 "src/analysis_contract.py": Path(sys.modules["analysis_contract"].__file__)}
    result["producer"] = {"service": SERVICE, "version": VERSION,
                          "resourceHash": content_hash({name: path.read_text(encoding="utf-8") for name, path in resources.items()})}
    return {"schemaVersion": 1, "schema": "workflow-result/v1", "status": "ok", "mode": "aggregate",
            "capability": SERVICE, "summary": f"Schritt {check['stepId']}: {result['verdict']}", "result": result}


def main() -> int:
    try:
        store = workspace()
        write_output(run(store, os.environ.get("REFERENCE_KEY"), os.environ.get("ANALYSIS_INPUT_PATH")))
        return 0
    except (ValueError, TypeError, KeyError, OSError) as error:
        print(f"[{SERVICE}] invalid input: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
