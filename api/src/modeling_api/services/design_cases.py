"""Turns a confirmed finding of the design check into one everyday case that a person can carry out in their database.

A case is a single change or search with the concrete values of that database. Fixed rules build it and tell from the answer
of the database whether the expected consequence occurred. A language model may only word it (services/user_tests.py), so
every case also has plain texts of its own. None of the texts names a rule or a repair.
"""

import re
from collections import defaultdict
from collections.abc import Iterator
from datetime import date
from typing import Any

from psycopg import sql

from modeling_api.db.store import Document
from modeling_api.services import user_databases

# The order in which the tests become tasks is that of the design check. Codes of PostgreSQL: not unique, missing, wrong format.
REFUSED = {"store_two_things": ("23505",), "store_alone": ("23502",), "split_field": ("22P02", "22007", "22008", "22003")}
TEXT = ("varchar", "char", "text")
# As in the design check (dagu/workflow-services/design-check/src/data.py).
SEPARATOR = re.compile(r"\s*[,;/|\n]\s*")
MIN_REPEATED = 2
MAX_TRIES = 5


class Database:
    """The tables with their diagram elements, and their rows."""

    def __init__(self, tables: list[Document], rows: dict[str, list[Document]]):
        self.tables = {table["name"]: table for table in tables}
        self.rows = rows

    def label(self, table: Document, name: str) -> str:
        return next((column["label"] for column in table["columns"] if column["name"] == name), "") or name

    def means(self, table: Document, name: str, values: Document) -> str | None:
        """What a reference stands for: a bare number says nothing to a person."""
        link = next((link for link in table["foreignKeys"] if link["columns"][-1] == name), None)
        if link is None:
            return None
        target = self.tables[link["references"]["table"]]
        partner = next((row for row in self.rows.get(target["name"], []) if all(
            _text(row.get(other)) == _text(values.get(own)) for own, other in zip(link["columns"], link["references"]["columns"], strict=True))), None)
        return _description(target, partner) if partner else None

    def fields(self, table: Document, values: Document) -> list[Document]:
        """Values of an entry as a person reads them."""
        return [{"label": self.label(table, column["name"]), "value": _text(values[column["name"]]), "means": self.means(table, column["name"], values)}
                for column in table["columns"] if values.get(column["name"]) is not None]

    def entry(self, table: Document, row: Document) -> str:
        """Enough to recognize one row: its key and what describes it."""
        shown = [name for name in table["primaryKey"]] + [name for name in _describing(table)[:1] if name not in table["primaryKey"]]
        return sentence(self.fields(table, {name: row.get(name) for name in shown}))


def sentence(fields: list[Document]) -> str:
    return ", ".join(f'{field["label"]} {field["value"]}' + (f' ({field["means"]})' if field["means"] else "") for field in fields)


def _text(value: Any) -> str | None:
    """PostgreSQL fills up char with blanks; they mean nothing."""
    return value if value is None else str(value).rstrip()


def _foreign(table: Document) -> set[str]:
    return {name for link in table["foreignKeys"] for name in link["columns"]}


def _describing(table: Document) -> list[str]:
    return [column["name"] for column in table["columns"] if column["type"] in TEXT and column["name"] not in _foreign(table)]


def _description(table: Document, row: Document) -> str | None:
    return next((row[name] for name in _describing(table) if row.get(name) is not None and name not in table["primaryKey"]), None)


def _key(table: Document, row: Document) -> Document:
    return {name: row[name] for name in table["primaryKey"]}


def build(finding: Document, rejections: list[Document], database: Database) -> Iterator[Document]:
    """Possible cases for a confirmed finding, best first; the caller keeps the first one whose consequence really occurs."""
    table = database.tables.get(finding["table"])
    if table is None or not finding["evidence"]:
        return
    rows = finding["evidence"]["rows"]
    if finding["evidence"]["rejected"]:
        cases = (_insert(finding, table, rejections[index]["values"], rows, database) for index in finding["evidence"]["rejected"])
    elif finding["test"] == "change_fact":
        cases = _change(finding, table, rows, database)
    elif finding["test"] == "delete_one":
        cases = _delete(finding, table, rows, database)
    elif finding["test"] == "split_field":
        cases = _search(finding, table, rows, database)
    elif finding["test"] == "add_value":
        cases = (_full(finding, table, row, database) for row in rows)
    else:
        # Something new that nobody wrote a row for would have to be invented.
        return
    for number, case in enumerate(cases):
        if number == MAX_TRIES:
            return
        yield {"findingId": finding["id"], "test": finding["test"], "table": table["name"], "tableLabel": table["label"] or table["name"], "columns": finding["columns"],
               "elementIds": finding["elementIds"], "tableElementId": table["elementId"], "key": {}, "values": {}, "stored": [], "about": None, "background": "", **case}


def _insert(finding: Document, table: Document, values: Document, rows: list[Document], database: Database) -> Document:
    known = {column["name"] for column in table["columns"]}
    values = {name: _text(value) for name, value in values.items() if value is not None and name in known}
    fields, name = database.fields(table, values), table["label"] or table["name"]
    stored = [row for row in rows if all(_text(row.get(column)) == values.get(column) for column in table["primaryKey"])][:1] if finding["test"] == "store_two_things" else []
    missing = [database.label(table, column) for column in finding["columns"] if column not in values]
    event = f'Something new has to be recorded in "{name}": {sentence(fields)}.' + (f' There is no {", ".join(missing)} for it yet.' if missing else "")
    return {
        "kind": "insert", "values": values, "stored": stored, "fields": fields, "event": event,
        "elements": {column["name"]: column["elementId"] for column in table["columns"]},
        # Without it, the language model takes the second Müller for the first one, who has moved.
        "background": f"Already stored: {sentence(database.fields(table, stored[0]))}. In real life, the new entry is a different one, not a correction." if stored else "",
        "wish": f'In "{name}" there is both {sentence(database.fields(table, stored[0]))} and, as a different entry, {sentence(fields)}.' if stored else event,
        "mentions": [_alternatives(field) for field in fields if _belongs(field, finding, table, database)],
        "question": "What will the database do with this entry, and what will the table contain afterwards?",
        "reflection": "Compare the new entry with the one that is already there. Are they the same in real life, and how would the database notice?" if stored
        else "Can this happen in real life? What would have to be made up so that the entry can be stored now?" if missing
        else "What exactly did you want to record, and what does this place in the table expect?"}


def _belongs(field: Document, finding: Document, table: Document, database: Database) -> bool:
    return field["label"] in {database.label(table, name) for name in finding["columns"]}


def _alternatives(field: Document) -> list[str]:
    return [text for text in (field["value"], field["means"]) if text]


def _groups(rows: list[Document], name: str) -> dict[str, list[Document]]:
    groups = defaultdict(list)
    for row in rows:
        if row.get(name) is not None:
            groups[row[name]].append(row)
    return groups


def _dependency(finding: Document, table: Document, rows: list[Document]) -> tuple[str, list[str]] | None:
    """The column that the others in the finding follow; chosen like in the design check, which only names all of them."""
    fixed, best = _foreign(table) | set(table["primaryKey"]), None
    for name in finding["columns"]:
        repeated = [group for group in _groups(rows, name).values() if len(group) > 1]
        if len(repeated) < MIN_REPEATED:
            continue
        dependents = [other for other in finding["columns"] if other != name and other not in fixed and all(len({row.get(other) for row in group}) == 1 for group in repeated)
                      and len({row.get(other) for row in rows} - {None}) > 1]
        if dependents and (best is None or len(dependents) > len(best[1])):
            best = name, dependents
    return best


def _change(finding: Document, table: Document, group: list[Document], database: Database) -> Iterator[Document]:
    rows = database.rows[table["name"]]
    if not (found := _dependency(finding, table, rows)):
        return
    source, dependents = found
    # A value that several others share, such as a city, changes more often in reality than a name or a number.
    for target in sorted(dependents, key=lambda name: len({row[name] for row in rows})):
        row = group[0]
        others = sorted({other[target] for other in rows} - {row[target], None})
        if row[target] is None or not others:
            continue
        about, new = {"label": database.label(table, source), "value": row[source], "means": database.means(table, source, row)}, others[0]
        label = database.label(table, target)
        yield {
            "kind": "update", "key": _key(table, row), "values": {target: new}, "about": {"column": source, "target": target, "value": row[source], "text": sentence([about])},
            "fields": [{"label": label, "value": f"{row[target]} → {new}", "means": None}], "entry": database.entry(table, row),
            "event": f'{label} of {sentence([about])} changes from {row[target]} to {new}. You record this in the entry {database.entry(table, row)}.',
            "mentions": [_alternatives(about), [new]],
            "question": f"What will the table say about {label} of {sentence([about])} afterwards?",
            "reflection": f"Someone asks you for {label} of {sentence([about])}. What do you answer, and what would you have to do so that there is only one answer?"}


def _delete(finding: Document, table: Document, singles: list[Document], database: Database) -> Iterator[Document]:
    if not (found := _dependency(finding, table, database.rows[table["name"]])):
        return
    source, dependents = found
    for row in singles:
        about = {"label": database.label(table, source), "value": row[source], "means": None}
        if row[source] is None:
            continue
        yield {
            "kind": "delete", "key": _key(table, row), "about": {"column": source, "value": row[source], "text": sentence([about])}, "stored": [row],
            "fields": database.fields(table, row), "entry": database.entry(table, row), "lost": sentence(database.fields(table, {name: row.get(name) for name in dependents})),
            "event": f'The entry {database.entry(table, row)} in "{table["label"] or table["name"]}" is no longer needed and is deleted.',
            "mentions": [_alternatives(about)],
            "question": f"What will the database still know about {sentence([about])} afterwards?",
            "reflection": f"Only the entry should go. Is {sentence([about])} gone in real life as well?"}


def _search(finding: Document, table: Document, rows: list[Document], database: Database) -> Iterator[Document]:
    name = finding["columns"][0]
    label, whole = database.label(table, name), {row[name] for row in database.rows[table["name"]]}
    for row in rows:
        for part in SEPARATOR.split((row[name] or "").strip()):
            if part and part not in whole:
                yield {
                    "kind": "search", "values": {name: part}, "about": {"column": name, "value": part, "text": f"{label} {part}"}, "stored": [row],
                    "fields": [{"label": label, "value": part, "means": None}], "entry": database.entry(table, row),
                    "event": f'You want to know which entries of "{table["label"] or table["name"]}" have {label} {part}, and search for exactly this value.',
                    "mentions": [[part]],
                    "question": "Which entries will this search find?",
                    "reflection": f"Look at the entry {database.entry(table, row)}. What is stored in {label} there, and what would you have to do if only {part} changed?"}
                break


def _full(finding: Document, table: Document, row: Document, database: Database) -> Document:
    labels = [database.label(table, name) for name in finding["columns"]]
    thing = re.sub(r"[\W\d_]+$", "", labels[0]) or labels[0]
    entry = database.entry(table, row)
    return {
        "kind": "full", "key": _key(table, row), "about": {"column": finding["columns"][0], "value": thing, "text": thing}, "stored": [row], "entry": entry,
        "fields": database.fields(table, {name: row.get(name) for name in finding["columns"]}),
        "event": f'One more {thing} has to be recorded for the entry {entry} in "{table["label"] or table["name"]}".',
        "mentions": [],
        "question": f"Where in the table will you enter the additional {thing}?",
        "reflection": f"How many {thing} can there be in real life, and how many does your table expect?"}


def statements(case: Document, table: Document) -> list[sql.Composed]:
    """What the person does, and where needed a look at its effect."""
    about = case["about"]
    if case["kind"] == "insert":
        return [user_databases.insert_statement(table, case["values"])]
    if case["kind"] == "update":
        return [user_databases.update_statement(table, case["key"], case["values"]), user_databases.select_statement(table, [*table["primaryKey"], about["target"]], {about["column"]: about["value"]})]
    if case["kind"] == "delete":
        return [user_databases.delete_statement(table, case["key"]), user_databases.select_statement(table, table["primaryKey"], {about["column"]: about["value"]})]
    if case["kind"] == "search":
        return [user_databases.select_statement(table, [column["name"] for column in table["columns"]], case["values"])]
    return [user_databases.select_statement(table, case["columns"], case["key"])]


def consequence(case: Document, results: list[Document]) -> str | None:
    """The observed consequence as a fact, or None if it did not occur."""
    first, last = results[0], results[-1]
    if case["kind"] == "insert":
        return "The database did not accept this entry. It cannot be stored in your tables." if first["code"] in REFUSED[case["test"]] else None
    if last["error"]:
        return None
    if case["kind"] == "update":
        found = dict.fromkeys(row[case["about"]["target"]] for row in last["rows"])
        return f'Your tables now give {len(found)} different answers for {case["about"]["text"]}: {", ".join(value or "nothing" for value in found)}.' if len(found) > 1 else None
    if case["kind"] == "delete":
        return f'With this entry, everything about {case["about"]["text"]} is gone, also {case["lost"]}.' if first["rowCount"] and not last["rows"] else None
    if case["kind"] == "search":
        return f'The search finds nothing, although {case["about"]["value"]} is in the entry {case["entry"]}.' if not last["rows"] else None
    return f'All {len(case["columns"])} places for {case["about"]["text"]} are taken in this entry. There is no room for one more.' if last["rows"] and None not in last["rows"][0].values() else None


def replay(case: Document, database: Database, still_suspected: bool) -> tuple[Document, list[Document]] | None:
    """The table that took the place of the former one after a revision, and the same entries for it. None if they cannot be carried over."""
    table = next((table for table in database.tables.values() if table["elementId"] == case["tableElementId"]), None)
    if case["kind"] != "insert" or table is None:
        return None
    foreign, partners = _foreign(table), {}
    for link in table["foreignKeys"]:
        rows = database.rows.get(link["references"]["table"], [])
        partners |= {own: rows[0][other] if rows else None for own, other in zip(link["columns"], link["references"]["columns"], strict=True)}
    # Columns of a relationship all belong to the same element, so only those with an element of their own can be recognized.
    former = {element: name for name, element in case["elements"].items() if list(case["elements"].values()).count(element) == 1}
    entries = []
    for number, values in enumerate([*case["stored"], case["values"]]):
        entry = {}
        for column in table["columns"]:
            name, before = column["name"], former.get(column["elementId"])
            if name in foreign:
                # A new entry that had no partner before must not get one now.
                if not (case["test"] == "store_alone" and column["elementId"] in case["elementIds"][1:]):
                    entry[name] = partners[name]
            elif column["technical"]:
                continue
            elif before in values and values[before] is not None:
                entry[name] = _text(values[before])
            elif not column["nullable"] or name in table["primaryKey"]:
                # Two things only get different new values where the design has a place that tells them apart.
                entry[name] = _sample(column, database.rows.get(table["name"], []), number if not still_suspected else 0)
        entries.append({name: value for name, value in entry.items() if value is not None})
    # The last case was also a wish for the new rows, so an entry may already be there.
    stored = [{name: _text(value) for name, value in row.items()} for row in database.rows.get(table["name"], [])]
    return table, [entry for entry in entries if not any(entry.items() <= row.items() for row in stored)]


def _sample(column: Document, rows: list[Document], number: int) -> str:
    if column["type"] == "integer":
        return str(max((int(row[column["name"]]) for row in rows if row.get(column["name"])), default=0) + 1 + number)
    simple = {"decimal": "0", "boolean": "false", "date": date.today().isoformat(), "time": "12:00", "datetime": f"{date.today().isoformat()} 12:00"}
    return simple.get(column["type"]) or f"{number + 1}-new"[:column.get("length") or 255]
