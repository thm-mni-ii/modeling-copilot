"""Turns what the check of a design found into cases that a person can try in their own database.

A case is a single change or search with concrete values from the rows. Fixed rules build it and read from the answer of the
database whether the design can do it. A language model may only word it (services/design_evidence.py), so every case also has
a plain text of its own.
"""

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from psycopg import sql

from modeling_api.db.store import Document
from modeling_api.services import user_databases

# Codes of PostgreSQL: not unique, missing, wrong format or too long. A missing partner row only follows from another refusal.
TAKEN, MISSING, FORMAT = ("23505",), ("23502",), ("22P02", "22007", "22008", "22003", "22001")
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


# What to try


def candidates(findings: list[Document], rejections: list[Document], trials: list[Document], database: Database) -> list[tuple[Document, Iterator[Document]]]:
    """What is worth trying, each with possible cases, best first: (what it shows, cases). The caller keeps the first case that the
    design really cannot handle."""
    result = []
    for finding in findings:
        table, evidence = database.tables.get(finding["table"]), finding["evidence"]
        if table is None:
            continue
        # Equal values in a few rows can be a coincidence, and only a person or a language model can tell.
        doubtful = finding["status"] == "suspected"
        if doubtful and finding["test"] != "split_field" and (finding["basis"] or {}).get("kind") != "normal_form":
            continue
        shows = {"test": finding["test"], "findingId": finding["id"], "columns": finding["columns"], "elementIds": finding["elementIds"], "doubt": None, "basis": finding["basis"],
                 "seen": "rejected" if evidence and evidence["rejected"] else "rows" if evidence else "trial"}
        refused = [rejections[index]["values"] for index in evidence["rejected"]] if evidence else []
        if finding["test"] == "split_field" and evidence and evidence["rows"]:
            # A single title with a comma may just be a title, but several numbers of the same form are no phrase.
            name = finding["columns"][0]
            if doubtful or (finding["origin"] == "data" and len(evidence["rows"]) == 1 and not re.search(r"\d", evidence["rows"][0][name])):
                shows["doubt"] = _doubt(f'What is "{evidence["rows"][0][name]}"?', "one value whose parts only make sense together, like a title, a place or an address", "several values that could each stand alone")
        if finding["test"] == "change_fact":
            # One dependency has up to three consequences. If the other thing has a table of its own, it cannot get lost.
            if found := _dependency(finding, table, database.rows[table["name"]]):
                if doubtful:
                    source, target = database.label(table, found[0]), " or ".join(database.label(table, name) for name in found[1])
                    shows["doubt"] = _doubt(f'How do {source} and {target} in "{_title(table)}" belong together?', f"two entries with the same {source} can well have a different {target}", f"the same {source} normally has the same {target}")
                result.append((shows, _change(*found, table, database)))
                if found[0] not in _foreign(table):
                    result += [(shows | {"test": "store_alone"}, _alone(*found, table, database)), (shows | {"test": "delete_one"}, _delete(*found, table, database))]
        elif refused:
            result.append((shows, _refused(refused, table, evidence["rows"], database)))
        elif finding["test"] == "store_two_things":
            result.append((shows, (_again if set(finding["columns"]) <= _foreign(table) else _same_details)(finding["columns"], table, database)))
        elif finding["test"] == "store_alone" and set(finding["columns"]) <= _foreign(table):
            result.append((shows, _without_partner(finding["columns"], table, database)))
        elif evidence and finding["test"] == "split_field":
            result.append((shows, _search(finding["columns"][0], table, evidence["rows"], database)))
        elif evidence and finding["test"] == "add_value":
            result.append((shows, _full(finding["columns"], table, evidence["rows"], database)))
    # Refused for a reason that the structure did not suggest: a limit of the design, or a mistake in the row.
    groups, tried = defaultdict(list), [trial["row"] for trial in trials if "row" in trial]
    for item in rejections:
        if item["cause"] in ("format", "other", "duplicate") and item["values"] in tried:
            continue
        if item["cause"] == "duplicate" and (more := _further_partner(item, database)):
            result.append(_tried("second partner", more[0], database.tables[item["table"]], more[1], database, stored=True))
            continue
        if item["findingId"] is None and item["followsFrom"] is None and item["cause"] != "reference" and item["table"] in database.tables:
            groups[item["table"], item["error"].split("=(")[0].split(" Failing row")[0]].append(item["values"])
    for (name, error), refused in groups.items():
        table = database.tables[name]
        # Not only the key can be taken: a partner that is allowed once has a rule of its own.
        taken = [column.strip().strip('"') for column in error.split("Key (")[-1].rstrip(") ").split(",")] if error.startswith("duplicate key") else []
        names = taken if taken and set(taken) <= {column["name"] for column in table["columns"]} else table["primaryKey"]
        key, doubt = " and ".join(database.label(table, column) for column in names), _doubt("How ordinary is such an entry?", "a mistake, it makes no sense in real life", "it occurs in real life")
        if taken:
            doubt = (_doubt(f'What is {key} in "{_title(table)}"?', "a code, number or abbreviation that is given to one only", "a name or title that several can have") if len(names) == 1 and not set(names) & _foreign(table)
                     else _doubt(f'Can there be two different entries of "{_title(table)}" with the same {key}?', "no, never in real life", "yes, this can happen"))
        shows = {"test": "refused_row", "findingId": None, "columns": names, "elementIds": [table["elementId"]], "doubt": doubt, "basis": None, "seen": "rejected"}
        result.append((shows, _refused(refused, table, database.rows[name], database, names)))
    for table in database.tables.values():
        result += _notations(table, database.rows.get(table["name"], []), database)
    for trial in trials:
        table = database.tables.get(trial["table"])
        if trial["kind"] == "calculated":
            if table and {column["name"] for column in table["columns"]} >= {*trial["values"], trial["against"]}:
                result.append(_calculated(next(iter(trial["values"])), trial["against"], table, database.rows[table["name"]], database))
            continue
        key = trial.get("key") or ({name: trial["row"].get(name) for name in table["primaryKey"]} if table else {})
        row = next((row for row in database.rows.get(trial["table"], []) if all(_same(row.get(name), value) for name, value in key.items())), None)
        stored = row is not None
        # A value of the wrong type is about the refused row itself; otherwise the row was refused, or tables and rows have changed since.
        row = row or trial.get("row")
        if table and row and {column["name"] for column in table["columns"]} >= {*row, *trial["values"]}:
            result.append(_tried(trial["kind"], {name: str(value) for name, value in trial["values"].items()}, table, row, database, stored=stored))
    return result


def _doubt(question: str, accident: str, limit: str) -> Document:
    """A question about the world with two answers: the values are to blame, or the design."""
    return {"question": question, "accident": accident, "limit": limit}


def _case(table: Document, kind: str, event: str, **more: Any) -> Document:
    return {"kind": kind, "table": table["name"], "event": event, "key": {}, "values": {}, "stored": [], "about": None, "entry": None, "lost": "", "refused": (*TAKEN, *MISSING, *FORMAT), "look": None} | more


def _same(stored: Any, given: Any) -> bool:
    """The database may have written a number in another way."""
    return _text(stored) == _text(given) or (None not in (stored, given) and (number := _number(str(stored))) is not None and number == _number(str(given)))


def _number(text: str) -> Decimal | None:
    try:
        return Decimal(text.strip())
    except InvalidOperation:
        return None


def _title(table: Document) -> str:
    return table["label"] or table["name"]


def _refused(refused: list[Document], table: Document, rows: list[Document], database: Database, names: list[str] | None = None) -> Iterator[Document]:
    known = {column["name"] for column in table["columns"]}
    for row in refused:
        values = {name: _text(value) for name, value in row.items() if value is not None and name in known}
        stored = [other for other in rows if all(_text(other.get(name)) == values.get(name) for name in names or table["primaryKey"])][:1]
        missing = [database.label(table, column["name"]) for column in table["columns"] if not column["nullable"] and column["name"] not in values and not column["technical"]]
        yield _record(table, values, database, stored=stored, missing=missing, names=names)


def _record(table: Document, values: Document, database: Database, stored: list[Document] | None = None, missing: list[str] | None = None, names: list[str] | None = None) -> Document:
    event = f'You record something new in "{_title(table)}": {sentence(database.fields(table, values))}.'
    if stored:
        # Without it, the language model takes the second Müller for the first one, who has moved.
        names = names or table["primaryKey"]
        what = "The same happens a second time" if set(table["primaryKey"]) & _foreign(table) else f"The new entry is another one that only has the same {', '.join(database.label(table, name) for name in names)}"
        event += f" Already stored is {sentence(database.fields(table, stored[0]))}. {what}. It is not a correction."
    if missing:
        event += f" There is no {', '.join(missing)} for it yet."
    return _case(table, "insert", event, values=values, stored=stored or [])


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
        groups = _groups(rows, name).values()
        dependents = [other for other in finding["columns"] if other != name and other not in fixed and _agree(groups, other)
                      and len({row.get(other) for row in rows} - {None}) > 1]
        if dependents and (best is None or len(dependents) > len(best[1])):
            best = name, dependents
    return best


def _agree(groups: Iterable[list[Document]], name: str) -> bool:
    """A missing value says nothing about what belongs together."""
    repeated = [values for group in groups if len(values := [row[name] for row in group if row.get(name) is not None]) > 1]
    return len(repeated) >= MIN_REPEATED and all(len(set(values)) == 1 for values in repeated)


def _change(source: str, dependents: list[str], table: Document, database: Database) -> Iterator[Document]:
    rows = database.rows[table["name"]]
    group = max(_groups(rows, source).values(), key=len)
    # A value that several others share, such as a city, changes more often in reality than a name or a number.
    for target in sorted(dependents, key=lambda name: len({row[name] for row in rows})):
        row = next((row for row in group if row[target] is not None), None)
        others = sorted({other[target] for other in rows} - {row[target], None}) if row else []
        if not others:
            continue
        about, label, new = sentence(database.fields(table, {source: row[source]})), database.label(table, target), others[0]
        yield _case(table, "update", f'{label} of {about} changes from {row[target]} to {new}. You change this in the entry {database.entry(table, row)} of "{_title(table)}". {len(group)} entries mention {about}.',
                    key=_key(table, row), values={target: new}, about=f"{label} of {about}", entry=database.entry(table, row), stored=group,
                    look={"table": table["name"], "columns": [*table["primaryKey"], target], "where": {source: row[source]}, "target": target})


def _alone(source: str, dependents: list[str], table: Document, database: Database) -> Iterator[Document]:
    rows = database.rows[table["name"]]
    for group in sorted(_groups(rows, source).values(), key=len):
        values = {name: _text(group[0][name]) for name in (source, *dependents) if group[0][name] is not None}
        about = sentence(database.fields(table, values))
        yield _case(table, "insert", f'You want to record only {about}, without an entry of "{_title(table)}" that it belongs to.', values=values, about=about, refused=MISSING)


def _delete(source: str, dependents: list[str], table: Document, database: Database) -> Iterator[Document]:
    for group in _groups(database.rows[table["name"]], source).values():
        if len(group) > 1:
            continue
        row, about = group[0], sentence(database.fields(table, {source: group[0][source]}))
        yield _case(table, "delete", f'The entry {database.entry(table, row)} in "{_title(table)}" is no longer needed and is deleted. It is the only one that mentions {about}.',
                    key=_key(table, row), about=about, stored=[row], entry=database.entry(table, row), lost=sentence(database.fields(table, {name: row.get(name) for name in dependents})),
                    look={"table": table["name"], "columns": [source, *dependents], "where": {source: row[source]}})


def _search(name: str, table: Document, rows: list[Document], database: Database) -> Iterator[Document]:
    label, whole = database.label(table, name), {row[name] for row in database.rows[table["name"]]}
    for row in rows:
        if part := next((part for part in SEPARATOR.split((row[name] or "").strip()) if part and part not in whole), None):
            yield _case(table, "search", f'You search "{_title(table)}" for the entries with {label} {part}.', values={name: part}, about=part, stored=[row], entry=database.entry(table, row))


def _full(columns: list[str], table: Document, rows: list[Document], database: Database) -> Iterator[Document]:
    label = database.label(table, columns[0])
    for row in rows:
        thing, entry = re.sub(r"[\W\d_]+$", "", label) or label, database.entry(table, row)
        yield _case(table, "full", f'The entry {entry} in "{_title(table)}" gets one more {thing}. You look for a free place.', key=_key(table, row), about=thing, stored=[row], entry=entry, columns=columns)


# What the language model would have to enter in a row, but the design may have no place for


def _tried(kind: str, values: Document, table: Document, row: Document, database: Database, *, stored: bool) -> tuple[Document, Iterator[Document]]:
    name, entry = next(iter(values)), database.entry(table, row)
    column, label, title = next(column for column in table["columns"] if column["name"] == name), database.label(table, name), _title(table)
    value, old, kept = values[name], _text(row[name]), {"key": _key(table, row), "stored": [row], "entry": entry}
    if kind == "second partner":
        partner, new = database.means(table, name, row) or old, database.means(table, name, values) or value
        other = _title(next(database.tables[link["references"]["table"]] for link in table["foreignKeys"] if name in link["columns"]))
        test, doubt = "second_partner", _doubt(f'How many of "{other}" does an entry of "{title}" have at the same time in real life?', "always exactly one", "sometimes several")
        basis = {"violates": "A relationship has to allow as many partners as there are in reality. This is no normal form.", "reason": f'An entry of "{title}" has one field for {label}, so it can belong to only one of "{other}".'}
        case = _case(table, "insert", f'The entry {entry} in "{title}" already belongs to {partner}. At the same time it also belongs to {new}, and both have to be stored.',
                     values={other: _text(value) for other, value in (row | values).items() if value is not None}, **kept) | {"refused": TAKEN}
        cases = [case] if old is not None and any(_text(row[other]) != given for other, given in values.items()) else []
    else:
        kind_of = f"{column['type']}({column['length']})" if column["type"] in TEXT else column["type"]
        test, doubt = "wrong_type", _doubt(f'Is "{value}" an ordinary {label} for {entry}?', "no, nobody would really enter this there", "yes, people write it like this")
        basis = {"violates": "The data type has to hold every value that occurs. This is no normal form.", "reason": f'{label} has the type {kind_of}, which cannot hold "{value}" as it is.'}
        if stored:
            cases = [_case(table, "enter", f'You enter {value} as {label} of {entry} in "{title}".', values=values, about=label, type=kind_of, entered=(name, value), **kept)]
        else:
            new = {other: _text(content) for other, content in row.items() if content is not None}
            cases = [_case(table, "enter", f'You record something new in "{title}": {sentence(database.fields(table, new))}. The {label} is written as {value}.',
                           values=new, about=label, type=kind_of, entered=(name, value))]
    return {"test": test, "findingId": None, "columns": list(values), "elementIds": _elements(table, [name]), "doubt": doubt, "basis": basis, "seen": "trial" if stored else "rejected"}, iter(cases)


def _further_partner(item: Document, database: Database) -> tuple[Document, Document] | None:
    """A refused row that repeats a stored one except for one partner: the reference and the stored row."""
    table, given = database.tables.get(item["table"]), item["values"]
    if table is None or set(table["primaryKey"]) & _foreign(table):
        return None
    row = next((row for row in database.rows[table["name"]] if all(_same(row[name], given.get(name)) for name in table["primaryKey"])), None)
    changed = {name for name, value in given.items() if row and name in row and value is not None and not _same(row[name], value)}
    link = next((link for link in table["foreignKeys"] if changed and changed <= set(link["columns"])), None)
    return ({name: _text(given[name]) for name in link["columns"]}, row) if link else None


def _calculated(name: str, source: str, table: Document, rows: list[Document], database: Database) -> tuple[Document, Iterator[Document]]:
    """The language model only says which column follows from which; that they can disagree is tried here."""
    label, other, title = database.label(table, name), database.label(table, source), _title(table)
    pairs = [(row, _text(partner[name])) for row in rows for partner in rows if None not in (row[name], row[source], partner[name]) and not _same(row[name], partner[name]) and row[source] != partner[source]]
    cases = (_case(table, "contradict", f'In the entry {database.entry(table, row)} of "{title}", {label} is changed from {_text(row[name])} to {value}. {other} stays {_text(row[source])}.',
                   key=_key(table, row), values={name: value}, about=label, stored=[row], entry=database.entry(table, row), against=f"{other} {_text(row[source])}",
                   look={"table": table["name"], "columns": [*table["primaryKey"], name, source], "where": _key(table, row)}) for row, value in pairs)
    return {"test": "contradiction", "findingId": None, "columns": [name, source], "elementIds": _elements(table, [name, source]), "seen": "trial",
            "doubt": _doubt(f'Somebody knows {other} and the other columns of an entry in "{title}". Is {label} then only a matter of arithmetic?', "no, it is a fact of its own or has to be looked up", "yes, like an age or a total"),
            "basis": {"violates": "A value that can be worked out from others should not be stored a second time.", "reason": f"{label} and {other} are stored separately, so the database cannot notice when they no longer agree."}}, cases


def _notations(table: Document, rows: list[Document], database: Database) -> list[tuple[Document, Iterator[Document]]]:
    """Text columns that hold days, times or amounts, where the same value can be written in two ways."""
    result = []
    for name in _describing(table):
        found = [(row, _text(row[name]), other) for row in rows if row[name] is not None and (other := _other_notation(_text(row[name])))]
        filled = sum(row[name] is not None for row in rows)
        if len(found) < 2 or len(found) * 5 < filled * 4:
            continue
        label = database.label(table, name)
        cases = [_case(table, "notation", f'In "{_title(table)}", the {label} of the entry {database.entry(table, row)} is written as {other} instead of {value}. Then somebody searches for {value}.',
                       key=_key(table, row), values={name: other}, about=value, stored=[row], entry=database.entry(table, row)) for row, value, other in found]
        result.append(({"test": "other_notation", "findingId": None, "columns": [name], "elementIds": _elements(table, [name]), "doubt": None, "seen": "trial",
                        "basis": {"violates": "The data type should allow only one notation of a value. This is no normal form.",
                                  "reason": f"{label} is text, so the database does not know that both notations mean the same. It can neither compare nor sort them correctly."}}, iter(cases)))
    return result


def _other_notation(text: str) -> str | None:
    """The same day, time or amount in another common notation; None if it is none of these for sure."""
    for form, other in (("%Y-%m-%d", "%d.%m.%Y"), ("%d.%m.%Y", "%Y-%m-%d"), ("%d.%m.%y", "%Y-%m-%d"), ("%d/%m/%Y", "%Y-%m-%d"), ("%H:%M", "%H.%M Uhr"), ("%H:%M Uhr", "%H:%M"), ("%H.%M Uhr", "%H:%M")):
        try:
            return datetime.strptime(text, form).strftime(other)
        except ValueError:
            continue
    # A number without a currency could just as well be a code.
    amount = re.fullmatch(r"(\d+)[.,](\d{2})\s*(?:€|EUR|Euro)", text)
    return f"{amount[1]}.{amount[2]}" if amount else None


def _elements(table: Document, names: list[str]) -> list[str]:
    return list(dict.fromkeys([table["elementId"], *(column["elementId"] for column in table["columns"] if column["name"] in names)]))


# Cases that no row has shown, put together from the values of those already there


def _pick(row: Document, names: list[str]) -> Document:
    return {name: _text(row.get(name)) for name in names}


def _others(rows: list[Document], number: int) -> list[Document]:
    """The remaining rows, starting behind this one, so that neighbouring cases use different details."""
    return rows[number + 1:] + rows[:number]


def _refers(link: Document, partner: Document) -> Document:
    return {own: _text(partner[other]) for own, other in zip(link["columns"], link["references"]["columns"], strict=True)}


def _next(column: Document, rows: list[Document]) -> str | None:
    """A new value that looks like those already there."""
    values = [_text(row[column["name"]]) for row in rows if row.get(column["name"]) is not None]
    if column["type"] == "integer":
        return str(max(map(int, values), default=0) + 1)
    if column["type"] in ("date", "datetime"):
        last = max(map(datetime.fromisoformat, values), default=datetime.combine(date.today(), datetime.min.time())) + timedelta(days=1)
        return last.date().isoformat() if column["type"] == "date" else last.isoformat(" ")
    if column["type"] not in TEXT:
        return next(iter(values), None)
    last, limit = values[-1] if values else "A1", column.get("length") or 255
    for number in range(1, len(values) + 2):
        found = re.search(r"\d+(?=\D*$)", last)
        value = f"{last[:found.start()]}{(int(found[0]) + number) % 10 ** len(found[0]):0{len(found[0])}d}{last[found.end():]}" if found else f"{last[:limit - 4]} {number + 1}"
        if value not in values:
            return value
    return None


def _entry(table: Document, base: Document, other: Document, fixed: Document, database: Database) -> Document:
    """A new row that takes its details from another one; `fixed` decides what the case is about."""
    rows, links = database.rows[table["name"]], {name: link for link in table["foreignKeys"] for name in link["columns"]}
    single, values = {name for names in table["uniques"] for name in names}, {}
    for column in table["columns"]:
        name = column["name"]
        if name in fixed:
            values[name] = fixed[name]
        elif name in links and name in single:
            free = _free(links[name], rows, database)
            values[name] = _refers(links[name], free[0])[name] if free else None
        elif name in links and name in table["primaryKey"]:
            values[name] = _text(base[name])
        elif column["technical"]:
            continue
        elif name in single or name in table["primaryKey"]:
            values[name] = _next(column, rows)
        else:
            values[name] = _text(other.get(name))
    return {name: value for name, value in values.items() if value is not None}


def _free(link: Document, rows: list[Document], database: Database) -> list[Document]:
    """Partners that none of these rows refers to."""
    taken = [_pick(row, link["columns"]) for row in rows]
    return [partner for partner in database.rows.get(link["references"]["table"], []) if _refers(link, partner) not in taken]


def _same_details(names: list[str], table: Document, database: Database) -> Iterator[Document]:
    rows = database.rows[table["name"]]
    for number, base in enumerate(rows):
        other = next((row for row in _others(rows, number) if _pick(row, names) != _pick(base, names)), None)
        if other:
            yield _record(table, _entry(table, base, other, _pick(base, names), database), database, stored=[base]) | {"refused": TAKEN}


def _again(names: list[str], table: Document, database: Database) -> Iterator[Document]:
    rows = database.rows[table["name"]]
    for number, base in enumerate(rows):
        # Later than everything so far: the same thing at the same time would not be a second one.
        later = {column["name"]: _next(column, rows) for column in table["columns"] if column["type"] in ("date", "datetime") and base.get(column["name"]) is not None}
        yield _record(table, _entry(table, base, next(iter(_others(rows, number)), base), later | _pick(base, names), database), database, stored=[base]) | {"refused": TAKEN}


def _without_partner(names: list[str], table: Document, database: Database) -> Iterator[Document]:
    rows = database.rows[table["name"]]
    for number, base in enumerate(rows):
        values = _entry(table, base, next(iter(_others(rows, number)), base), dict.fromkeys(names), database)
        yield _record(table, values, database, missing=[database.label(table, name) for name in names]) | {"refused": MISSING}


# Trying a case


def statements(case: Document, tables: dict[str, Document]) -> list[sql.Composed]:
    """What the person does, and where needed a look at its effect."""
    table, look = tables[case["table"]], case.get("look")
    effect = [user_databases.select_statement(tables[look["table"]], look["columns"], look["where"])] if look else []
    if case["kind"] == "insert" or (case["kind"] == "enter" and not case["key"]):
        return [user_databases.insert_statement(table, case["values"])]
    if case["kind"] in ("update", "contradict"):
        return [user_databases.update_statement(table, case["key"], case["values"]), *effect]
    if case["kind"] == "delete":
        return [user_databases.delete_statement(table, case["key"]), *effect]
    if case["kind"] in ("enter", "notation"):
        # The new value can be part of the key.
        moved = {name: case["values"].get(name, value) for name, value in case["key"].items()}
        look = moved if case["kind"] == "enter" else {name: case["about"] for name in case["values"]}
        return [user_databases.update_statement(table, case["key"], case["values"]), user_databases.select_statement(table, [*table["primaryKey"], *case["values"]], look)]
    if case["kind"] == "search":
        return [user_databases.select_statement(table, [column["name"] for column in table["columns"]], case["values"])]
    return [user_databases.select_statement(table, case["columns"], case["key"])]


def observe(case: Document, results: list[Document]) -> tuple[bool | None, str | None]:
    """Whether the design can handle the case, and what was seen; None if the answer has another reason."""
    first, last, about = results[0], results[-1], case["about"]
    if case["kind"] == "insert":
        if first["code"] in case["refused"]:
            return False, "The database did not accept this entry. It cannot be stored in these tables."
        return (True, "The database accepted this entry and stored it.") if first["error"] is None else (None, None)
    if case["kind"] == "enter":
        name, value = case["entered"]
        if first["code"] in FORMAT:
            return False, f"The database did not accept {value}. {about} has the type {case['type']}."
        if first["error"] or not first["rowCount"] or not case["key"] or len(last["rows"]) != 1:
            return None, None
        stored = _text(last["rows"][0][name])
        # Another notation of the same number is no loss, but a leading zero of a phone number is.
        if stored == value.strip() or case["type"] not in ("integer", "decimal") or (case["type"] == "decimal" and _number(stored) == _number(value)):
            return True, f"The database stored {value}."
        return False, f"You entered {value}, but the database stored {stored}. It did not report an error."
    if last["error"]:
        return None, None
    if case["kind"] == "contradict":
        return (False, f"The database accepted the change. The entry now has {about} {next(iter(case['values'].values()))} and {case['against']}.") if first["rowCount"] and last["rows"] else (None, None)
    if case["kind"] == "notation":
        if not first["rowCount"]:
            return None, None
        moved = {name: case["values"].get(name, value) for name, value in case["key"].items()}
        found = any(all(_text(row[name]) == _text(value) for name, value in moved.items()) for row in last["rows"])
        return (True, "The search finds the entry.") if found else (False, f"The search for {about} does not find this entry, although it holds the same value.")
    if case["kind"] == "update":
        found = [value for value in dict.fromkeys(row[case["look"]["target"]] for row in last["rows"]) if value is not None]
        if not first["rowCount"] or not found:
            return None, None
        return (False, f"These tables now give {len(found)} different answers for {about}: {', '.join(found)}.") if len(found) > 1 else (True, f"One change was enough. These tables give one answer for {about}: {found[0]}.")
    if case["kind"] == "delete":
        if not first["rowCount"]:
            return None, None
        return (True, f"The entry is gone. {about} is still known.") if last["rows"] else (False, f"With this entry, everything about {about} is gone, also {case['lost']}.")
    if case["kind"] == "search":
        return (True, f"The search finds {len(last['rows'])} entries.") if last["rows"] else (False, f"The search finds nothing, although {about} is in the entry {case['entry']}.")
    if not last["rows"]:
        return None, None
    if None in last["rows"][0].values():
        return True, f"There is still a place for {about} in this entry."
    places = len(case["columns"])
    return False, (f"The only place for {about} is taken in this entry." if places == 1 else f"All {places} places for {about} are taken in this entry.") + " There is no room for one more."
