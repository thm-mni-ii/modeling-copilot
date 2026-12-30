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
VERSION = "1.1.0"
KINDS = ("modelElement", "connection")
# Own properties of a recognized object; differences elsewhere belong to other goals.
LOCAL_FACTS = ("type.", "connection.source", "connection.target", "connection.direction", "connection.endpoints")


def guide_check(bundle: dict) -> dict:
    check = bundle.get("guideCheck")
    keys = {"stepId", "cells", "allowExtras", "previousIssues"}
    require(isinstance(check, dict) and keys <= set(check) <= keys | {"start"},
            "guideCheck requires stepId, cells, allowExtras and previousIssues, optionally start")
    require(isinstance(check["stepId"], str) and check["stepId"], "guideCheck.stepId must be a non-empty string")
    require(isinstance(check["cells"], list) and all(
        isinstance(cell, dict) and set(cell) == {"cellId", "anyLabel"} and isinstance(cell["cellId"], str)
        and type(cell["anyLabel"]) is bool for cell in check["cells"]), "guideCheck.cells is invalid")
    require(type(check["allowExtras"]) is bool, "guideCheck.allowExtras must be a boolean")
    require(isinstance(check["previousIssues"], list) and len(check["previousIssues"]) <= 50
            and all(isinstance(key, str) for key in check["previousIssues"]), "guideCheck.previousIssues must be a list of strings")
    return {**check, "start": Start(check.get("start"), {cell["cellId"] for cell in check["cells"]})}


class Start:
    """What the learner found on the canvas, by cell id; empty for a step on a blank canvas.

    given: every object of the start model. kept: goals that already hold and must stay as they are.
    later: objects that only a later step changes; this step neither rewards nor rejects them.
    labels: old label per given object that has to change or go.
    """

    def __init__(self, start: dict | None, goals: set):
        start = start if start is not None else {"given": [], "kept": [], "later": [], "labels": {}}
        require(isinstance(start, dict) and set(start) == {"given", "kept", "later", "labels"}
                and all(isinstance(start[key], list) and all(isinstance(row, str) for row in start[key]) for key in ("given", "kept", "later"))
                and isinstance(start["labels"], dict) and all(isinstance(label, str) for label in start["labels"].values()), "guideCheck.start is invalid")
        self.given, self.kept, self.later = (set(start[key]) for key in ("given", "kept", "later"))
        self.labels = {ref: folded(label) for ref, label in start["labels"].items()}
        require(self.kept <= goals & self.given and self.later <= self.given - goals
                and self.labels.keys() <= self.given - self.kept - self.later,
                "guideCheck.start contradicts the goals of the step")
        # Given objects that no goal asks for any more.
        self.surplus = self.given - self.later - goals

    def still_named(self, identity: str, label: str) -> bool:
        return identity in self.labels and folded(label) == self.labels[identity]

    def stale(self, ref: str, wanted: str, partner: str, label: str) -> bool:
        """An old name proves nothing, even where the position fits."""
        return folded(label) != folded(wanted) and (self.still_named(ref, label) or self.still_named(partner, label))


def folded(label: str) -> str:
    return clean_label(label).strip().casefold()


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
        # The labels of a connection are nodes of their own.
        labels = {node["id"]: clean_label(node.get("label") or "") for node in graph["nodes"] if node.get("kind") == "connectionLabel"}
        self.parts, self.owner = {}, {}
        for row in graph["edges"]:
            if row.get("kind") == "contains" and labels.get(row["source"]):
                self.parts.setdefault(row["target"], []).append(labels[row["source"]])
            elif row.get("kind") == "contains":
                self.owner[row["source"]] = row["target"]
        definitions = [item for language in languages
                       for item in [*language["data"].get("elements", []), *language["data"].get("connections", [])]
                       if isinstance(item, dict) and item.get("type")]
        self.type_names = {item["type"]: item.get("defaultLabel") or item.get("label") or item["type"] for item in definitions}
        self.undirected = {item["type"] for item in definitions if item.get("undirected") is True}

    def label(self, identity: str) -> str:
        return clean_label(self.nodes[identity].get("label") or "").strip()

    def type_name(self, identity: str) -> str:
        native = self.nodes[identity].get("type")
        name = self.type_names.get(native, native or "Element")
        # Connectors are drawn as a symbol; "XOR" reads better in a sentence than "×".
        return name if any(char.isalpha() for char in name) else native.rsplit("-", 1)[-1].upper()

    def is_connection(self, identity: str) -> bool:
        return self.nodes[identity]["kind"] == "connection"

    def is_undirected(self, identity: str) -> bool:
        return self.nodes[identity].get("type") in self.undirected

    def content(self, identity: str) -> tuple:
        """Everything the learner can change about an object except its layout."""
        ends = self.ends.get(identity, {})
        pair = (ends.get("source"), ends.get("target"))
        return (self.nodes[identity].get("type"), self.label(identity), self.owner.get(identity),
                frozenset(pair) if self.is_undirected(identity) else pair, sorted(self.parts.get(identity, [])))

    def unnamed(self, identity: str) -> bool:
        """Still carries the label it was dropped with."""
        native = self.nodes[identity].get("type")
        return self.label(identity) in ("", self.type_names.get(native, native))

    def name(self, identity: str) -> str:
        """Submission wording; a connection fits after an article, see `the`."""
        if self.is_connection(identity):
            ends = self.ends.get(identity, {})
            complete = ends.keys() >= {"source", "target"} and all(end in self.nodes for end in ends.values())
            if self.is_undirected(identity):
                return f"Verbindung zwischen {self.name(ends['source'])} und {self.name(ends['target'])}" if complete else "lose Verbindung"
            return f"Pfeil von {self.name(ends['source'])} nach {self.name(ends['target'])}" if complete else "lose Pfeil"
        label = self.label(identity)
        return f"„{label if any(char.isalnum() for char in label) else self.type_name(identity)}“"

    def the(self, identity: str) -> str:
        """The object with its article: "der Pfeil von A nach B", "die Verbindung zwischen A und B", "„A“"."""
        if not self.is_connection(identity):
            return self.name(identity)
        return f"{'die' if self.is_undirected(identity) else 'der'} {self.name(identity)}"


def sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def states(analysis: dict, submission: Canvas, reference: Canvas, check: dict) -> tuple[dict, dict, set]:
    """State per goal cell, the submission object behind it and the unmatched submission objects."""
    start = check["start"]
    identities = {row["referenceId"]: row for row in analysis["annotations"]
                  if row.get("referenceId") in reference.nodes and row["target"]["id"] in submission.nodes and row.get("identity")}
    proven = {ref: row["target"]["id"] for ref, row in identities.items() if row["identity"]["status"] == "uniquely_supported"}
    goals = {cell["cellId"] for cell in check["cells"]}
    require(goals <= reference.nodes.keys(), "a goal cell is missing from the step model")
    # Untouched given objects are known by their id; equal labels must not make them ambiguous.
    intact = {ref for ref in (start.kept | start.later) & submission.nodes.keys() & reference.nodes.keys()
              if submission.content(ref) == reference.content(ref)}
    proven = {**{ref: sub for ref, sub in proven.items() if sub not in intact and ref not in intact}, **{ref: ref for ref in intact}}
    free = set(submission.nodes) - set(proven.values())
    result, partners = {}, dict(proven)

    def named(ref, partner):
        stale = not reference.is_connection(ref) and start.stale(ref, reference.label(ref), partner, submission.label(partner))
        return "unchanged" if stale else "met"

    for cell in check["cells"]:
        ref = cell["cellId"]
        if ref in intact:
            result[ref] = "met"
            continue
        if ref in proven:
            wrong = any(fact["status"] == "violated" and (fact["code"].startswith(LOCAL_FACTS)
                        # The label of a connection is a cardinality, not wording: it has no synonyms.
                        or reference.is_connection(ref) and fact["code"].startswith("label.")) for fact in identities[ref]["facts"])
            # An attribute in another class; its children or connections are goals of their own.
            misplaced = any(fact["status"] == "violated" and fact["code"].startswith("owner.") for fact in identities[ref]["facts"])
            # A given name belongs to the task: another wording is a change, not a synonym.
            renamed = ref in start.kept and proven[ref] == ref and not reference.is_connection(ref)
            result[ref] = "given" if renamed or (wrong or misplaced) and ref in start.kept and proven[ref] == ref \
                else "differs" if wrong else "misplaced" if misplaced else named(ref, proven[ref])
            continue
        if ref in start.kept and ref in free:
            free.discard(ref)
            partners[ref], result[ref] = ref, "given"
            continue
        node = reference.nodes[ref]
        partner = next((key for key in sorted(free, key=lambda key: (key != ref, key)) if submission.nodes[key].get("type") == node.get("type")
                        and (key == ref or key not in start.given)), None) if cell["anyLabel"] else None
        if partner:
            free.discard(partner)
            partners[ref] = partner
        result[ref] = named(ref, partner) if partner else "unsure" if ref in identities else "open"
    # A connection is as good as its ends: free-label goals are matched here, not by the matcher.
    for ref in [ref for ref, state in result.items() if state in ("open", "unsure") and reference.is_connection(ref)]:
        ends = {role: partners.get(end) for role, end in reference.ends.get(ref, {}).items()}

        def same_ends(key):
            other = submission.ends.get(key, {})
            return other == ends or reference.is_undirected(ref) and sorted(map(str, other.values())) == sorted(map(str, ends.values()))
        same = next((key for key in sorted(free) if submission.is_connection(key) and same_ends(key)
                     and submission.nodes[key].get("type") == reference.nodes[ref].get("type")), None) if all(ends.values()) else None
        if same:
            free.discard(same)
            partners[ref], result[ref] = same, "met"
    # What a later step changes may already be changed; that is no surplus.
    return result, partners, free - start.later


def findings(result: dict, partners: dict, free: set, submission: Canvas, reference: Canvas, check: dict) -> list[dict]:
    """Most useful observation first; an empty list means nothing is wrong, only unfinished."""
    found, start = [], check["start"]

    def add(key, text, cells):
        found.append({"issueKey": key, "text": text, "cellIds": cells})

    for ref in (ref for ref, state in result.items() if state == "differs"):
        cell = partners[ref]
        if submission.is_connection(cell):
            question = "Passen die verbundenen Elemente und die Kardinalität?" if submission.is_undirected(cell) else "Passen Start, Ziel und Richtung?"
            add("connection:differs", f"{sentence(submission.the(cell))} stimmt noch nicht ganz. {question}", [cell])
        else:
            add(f"type:{submission.nodes[cell].get('type')}", f"{submission.name(cell)} ist da, aber passt der Elementtyp „{submission.type_name(cell)}“ hier wirklich?", [cell])
    for ref in (ref for ref, state in result.items() if state == "misplaced"):
        add("placement", f"{submission.name(partners[ref])} gehört zu einem anderen Element. Wohin passt es laut Text?", [partners[ref]])
    for ref in (ref for ref, state in result.items() if state == "given"):
        add("given:changed", f"{sentence(submission.the(partners[ref]))} war vorgegeben und sollte so bleiben. Stell die Vorgabe wieder her.", [partners[ref]])
    for ref in (ref for ref, state in result.items() if state in ("open", "unsure") and ref in start.kept):
        add("given:missing", f"Ein vorgegebenes Element fehlt: {reference.name(ref)}." if not reference.is_connection(ref)
            else "Eine vorgegebene Verbindung fehlt. Stell die Vorgabe wieder her.", [])
    for ref in (ref for ref, state in result.items() if state == "unchanged"):
        add("given:unchanged", f"{submission.name(partners[ref])} passt so noch nicht zur Aufgabe. Was müsste hier stehen?", [partners[ref]])
    opened = [ref for ref, state in result.items() if state in ("open", "unsure")]
    proven = set(partners.values())
    goals = {pair for ref in result if reference.is_connection(ref) for ends in [reference.ends.get(ref, {})]
             for pair in [(partners.get(ends.get("source")), partners.get(ends.get("target")))]
             for pair in ([pair, pair[::-1]] if reference.is_undirected(ref) else [pair])}
    open_types = {reference.nodes[ref].get("type") for ref in opened if not reference.is_connection(ref)}
    # Elements first: a wrong connection often only hangs on a wrong element.
    for cell in sorted(free, key=lambda cell: (submission.is_connection(cell), cell)):
        named = cell in start.given and submission.nodes[cell].get("type") in open_types and cell in start.labels \
            and not start.still_named(cell, submission.label(cell))
        if cell in start.given and not named:
            add("given:unchanged", f"{sentence(submission.the(cell))} passt so noch nicht zur Aufgabe. Ändere oder lösche es."
                if not submission.is_connection(cell) else f"{sentence(submission.the(cell))} passt so noch nicht zur Aufgabe.", [cell])
        elif submission.is_connection(cell):
            ends = submission.ends.get(cell, {})
            source, target = ends.get("source"), ends.get("target")
            if not source or not target:
                add("connection:loose", "Eine Verbindung hängt noch lose. Zieh beide Enden auf ein Element." if submission.is_undirected(cell)
                    else "Ein Pfeil hängt noch lose. Zieh beide Enden auf ein Element.", [cell])
            elif {source, target} <= proven and (source, target) not in goals and any(reference.is_connection(ref) for ref in opened):
                reversed_goal = (target, source) in goals
                add("connection:reversed" if reversed_goal else "connection:other",
                    f"{sentence(submission.the(cell))} zeigt in die falsche Richtung." if reversed_goal
                    else f"{sentence(submission.the(cell))} gehört hier nicht hin.", [cell])
        elif submission.nodes[cell].get("type") in open_types and not submission.unnamed(cell):
            add("label", f"{submission.name(cell)} kann ich noch nicht zuordnen. Passt die Beschriftung?", [cell])
    if not check["allowExtras"] and not opened and not found and free:
        cells = sorted(free)
        add("extra", f"Fast! Eins ist noch zu viel auf der Karte: {submission.the(cells[0])}.", cells)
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
    if any(reference.is_undirected(ref) for ref in opened):
        return "missing:connection", "Es fehlt noch eine Verbindung." if len(opened) == 1 else f"Es fehlen noch {len(opened)} Verbindungen.", []
    return "missing:connection", "Es fehlt noch ein Pfeil." if len(opened) == 1 else f"Es fehlen noch {len(opened)} Pfeile.", []


def build(analysis: dict, submission: Canvas, reference: Canvas, check: dict) -> dict:
    result, partners, free = states(analysis, submission, reference, check)
    found = findings(result, partners, free, submission, reference, check)
    complete = all(state == "met" for state in result.values())
    # Surplus objects only matter for steps that ask for an exact model, given ones always.
    if complete and not found:
        verdict, message, cells = "done", None, []
    elif found:
        verdict = "attention"
        message, cells = {"tone": "attention", "text": found[0]["text"], "issueKey": found[0]["issueKey"]}, found[0]["cellIds"]
    else:
        key, text, cells = missing_text(result, partners, free, submission, reference)
        verdict = "unclear" if key == "unsure" else "progress"
        message = {"tone": "note", "text": text, "issueKey": key}
    # Given objects that only have to stay are no achievement; removing a surplus one is.
    surplus, work = check["start"].surplus, [state for ref, state in result.items() if ref not in check["start"].kept]
    solved = surplus - free - {partners[ref] for ref, state in result.items() if state == "unchanged"}
    return {"schema": "pirate-feedback/v1", "stepId": check["stepId"], "verdict": verdict,
            "met": sum(state == "met" for state in work) + len(solved), "expected": len(work) + len(surplus), "message": message,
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
