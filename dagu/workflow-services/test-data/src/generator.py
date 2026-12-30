"""Fill the tables of a relational schema with test data written by a language model.

One question brings the rows of all tables: ordinary and critical rows in two questions took longer and showed no more limits.
The rows follow the design as it is, also where it is wrong, because its mistakes are what they are meant to show. Everything that
has to be exact is left to code: artificial keys and the values behind references. The model only names a row by its position.
Whether a row fits the design is decided by the database, not here.
"""
import calendar
import re

# Values per question; more tables are written in several questions, each of which sees the rows before it.
MAX_VALUES = 500
MAX_WISHED = 60
MAX_LISTED = 40
DATE = "(19|20)[0-9]{2}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])"
TIME = "([01][0-9]|2[0-3]):[0-5][0-9]"
TEXT = ("varchar", "char", "text")
WHOLE = {"integer": 2**31 - 1, "bigint": 2**31 - 1, "smallint": 2**15 - 1}
# Everything else is written as text; the database converts and checks it.
FREE = {"type": "string", "minLength": 1, "maxLength": 40}
VALUES = {**{name: {"type": "integer", "minimum": -limit, "maximum": limit} for name, limit in WHOLE.items()}, "decimal": {"type": "number"}, "boolean": {"type": "boolean"},
          "date": {"type": "string", "pattern": f"^{DATE}$"}, "time": {"type": "string", "pattern": f"^{TIME}$"},
          "datetime": {"type": "string", "pattern": f"^{DATE} {TIME}$"}}

ROWS = """You write test data for the relational database of a student project. Today is {today}.
- Write realistic values as they would really be stored, in the language of the table names. Vary them; no placeholders, no numbering.
- Write about {size} rows for a table that stands on its own, somewhat more for a table that connects others, and fewer where \
reality has only a few. Numbers in the wishes are a rough guide.
- A row is a list with one value for each column, in the given order.
- A column "→ table" holds the position of a row of that table: 1 is its first row. Rows that are already there count first. \
Choose so that the row makes sense, and let some rows be chosen several times.
- Dates have to fit each other. What has already happened is dated today or earlier.
- null means that a value is missing. Use it in optional columns where this is ordinary.
- Take the tables exactly as they are, even where they are badly designed. Fill every column with what its name asks for, in its \
type, also if it is superfluous, belongs elsewhere or repeats something. A column that repeats a detail of a partner holds what the \
partner has. Never leave something out or put it into another column to make up for the design."""
CRITICAL = """
The data is also meant to show where the design reaches its limits. So the rows of a table are followed by fields for critical \
rows: ordinary events of this domain that a weak design cannot handle. Write them even if you expect the database to refuse them. \
Each has to be true to life, and each field is about something else:
{kinds}
Leave a field empty only if this cannot happen in reality. Positions count rows first, then critical rows.
In the rows, some columns may describe something else than the entry itself, so that one of them fixes the others. Let two or three \
such things occur in two or three rows each, always with the same details, and others only once. Everything else varies independently.
A field "as people write it" asks for {values} values for each column named there, as text. Forget the type that the design chose. \
Write what stands there in reality, on a form or a label: signs, blanks, letters, leading zeros, decimals and all characters \
included. All are ordinary, but each has another form, and the last one is the most awkward to store, as 12 and 12a for a house \
number, 35390 and 01067 for a postal code or 4 and 12.99 for a price. For a number that is only counted up, just go on counting.
Last, about columns and not about rows:
{trials}
Leave a field empty where the design suits reality. Do not make up values that nobody would enter.{more}"""
MANY = " Many such cases are wanted, so use the space of every field for different ones, as long as they are true to life."
# One field for each kind, because models fill a common one with the same kind again and again: what to write, how many rows, and
# whether a table can have it.
KINDS = {
    "again": ("exactly the same partners as in one row above once more, with other details, on another day if there are dates", 1, lambda table: bool(table["foreignKeys"])),
    "same day": ("exactly the same partners and the same date as in one row above, but another time, place or other detail, as with a second appointment in the afternoon", 1,
                 lambda table: bool(table["foreignKeys"]) and any(column["type"] in ("date", "datetime") for column in table["columns"])),
    "namesake": ("another person or thing that happens to have the same name or title as one above, but other details. Never the same code or number, since those are given only once", 1,
                 lambda table: any(column["type"] in TEXT for column in fields(table)[0])),
    "several values": ("new entries under a name or code of their own, where one detail of which people really have several at once has two or three values, as with phone numbers or interests. "
                       "All of them are written into the same field, separated by commas", 2, lambda table: any(column["type"] in TEXT for column in fields(table)[0])),
    "still missing": ("something new that is already known while a detail or partner is still missing: null, also in a required column", 1, lambda table: len(fields(table)[0]) + len(table["foreignKeys"]) > 1),
}

SHORT = 50


def typed(table: dict) -> list[dict]:
    """Columns whose type can refuse or change what a person enters, also a key that code numbers otherwise, but not one that the database numbers."""
    linked = {name for link in table["foreignKeys"] for name in link["columns"]}
    return [column for column in table["columns"] if column["name"] not in linked and not column.get("hasDefault")
            and (column["type"] not in TEXT or (column["length"] or SHORT + 1) <= SHORT)]


def single(table: dict) -> list[dict]:
    """References that give an entry exactly one partner."""
    return [column for link in table["foreignKeys"] if not set(link["columns"]) & set(table["primaryKey"]) for column in table["columns"] if column["name"] == link["columns"][0]]


# About columns or a row above: what to look for, how many, and the columns it is about.
TRIALS = {
    "calculated": ("columns whose value always follows from other columns of the same row, as an age from a date of birth or a total from price and number. "
                   "Name the calculated column and one that it follows from", 1,
                   lambda table: [column for column in fields(table)[0] if column["type"] not in TEXT and column["name"] not in table["primaryKey"]] if len(fields(table)[0]) > 1 else []),
    "second partner": ("the position of a row above that ordinarily has several partners at the same time where the table has room for only one, as a book has two authors; "
                       "then the column and the position of the further partner in its table", 1, single),
}


def order(tables: list[dict]) -> list[dict]:
    """Referenced tables first; within a cycle the order of the schema remains."""
    result, open_tables = [], list(tables)
    while open_tables:
        done = {table["name"] for table in result}
        ready = next((table for table in open_tables if all(
            key["references"]["table"] in done | {table["name"]} for key in table["foreignKeys"])), open_tables[0])
        result.append(ready)
        open_tables.remove(ready)
    return result


def fields(table: dict) -> tuple[list[dict], str | None]:
    """Columns the model writes, and the artificial key that code numbers."""
    linked = {name for key in table["foreignKeys"] for name in key["columns"]}
    own = [name for name in table["primaryKey"] if name not in linked]
    types = {column["name"]: column for column in table["columns"]}
    number = own[0] if len(own) == 1 and types[own[0]]["type"] in WHOLE else None
    return [column for name, column in types.items() if name not in linked and name != number], number


def required(table: dict, names: list[str]) -> bool:
    return not any(column["nullable"] for column in table["columns"] if column["name"] in names)


def describe(table: dict) -> str:
    unique = [table["primaryKey"], *table.get("uniques", [])]
    parts = [f"{'/'.join(link['columns'])} → {link['references']['table']}{' (each row at most once)' if link['columns'] in unique else ''}{'' if required(table, link['columns']) else ' optional'}"
             for link in table["foreignKeys"]]
    for column in fields(table)[0]:
        parts.append(f"{shown(column)}{' optional' if column['nullable'] else ''}")
    # The key is not mentioned: knowing it, models avoid exactly the ordinary cases that a weak key cannot store.
    return f"{table['name']}: [{', '.join(parts)}]"


def shown(column: dict) -> str:
    return f"{column['name']} {column['type']}" + (f"({column['length']})" if column["type"] in TEXT and column["length"] and column["length"] <= SHORT else "")


def row_schema(table: dict, critical: bool) -> dict:
    def value(schema: dict, optional: bool) -> dict:
        return {"anyOf": [schema, {"type": "null"}]} if optional or critical else schema

    items = [value({"type": "integer", "minimum": 1, "maximum": 999}, not required(table, link["columns"])) for link in table["foreignKeys"]]
    items += [value(VALUES.get(column["type"], {"type": "string", "minLength": 1, "maxLength": min(column["length"] or 200, 200)}), column["nullable"]) for column in fields(table)[0]]
    return {"type": "array", "prefixItems": items, "items": False, "minItems": len(items), "maxItems": len(items)}


def portions(tables: list[dict], size: int) -> list[list[dict]]:
    result, values = [[]], 0
    for table in order(tables):
        expected = size * (len(table["foreignKeys"]) + len(fields(table)[0]))
        if result[-1] and values + expected > MAX_VALUES:
            result.append([])
            values = 0
        result[-1].append(table)
        values += expected
    return result


def generate(complete, tables: list[dict], *, today: str, size: int, task: str = "", wishes: str = "", critical: list[str] | None = None, many: bool = False,
             existing: dict | None = None) -> tuple[dict[str, list[dict]], list[dict], int]:
    """New rows by table, trials, and how many of both pointed to nothing. `critical` holds suspicions about the design; None leaves
    critical rows and trials out, and `many` leaves twice the space for them."""
    known = {table["name"]: list((existing or {}).get(table["name"], [])) for table in tables}
    start, trials, unfit, dropped = {name: len(rows) for name, rows in known.items()}, [], [], 0
    instruction = ROWS.format(today=today, size=size)
    if critical is not None:
        instruction += CRITICAL.format(values=2 + many, more=MANY if many else "", **{name: "\n".join(f'- "{kind}": {text}' for kind, (text, *_more) in kinds.items()) for name, kinds in (("kinds", KINDS), ("trials", TRIALS))})
    for portion in portions(tables, size):
        parts = ["Tables:\n" + "\n".join(map(describe, tables if len(portion) == len(tables) else portion))]
        if task:
            parts.append(f"Task given to the students, for the setting only:\n{task}")
        if wishes:
            parts.append(f"Wishes for the test data:\n{wishes}")
        if critical:
            parts.append("Suspected limits of this design. Write rows for those that are ordinary in real life:\n" + "\n".join(f"- {item}" for item in critical))
        used = {link["references"]["table"] for table in portion for link in table["foreignKeys"]} | {table["name"] for table in portion}
        parts += [f"Already in {name}:\n" + "\n".join(f"{number}: {summary(row)}" for number, row in enumerate(known[name][:MAX_LISTED], 1)) for name in known if name in used and known[name]]
        amount = 1 + many
        offered = {f"{kind}: {table['name']}": (kind, table, columns, most * amount) for table in portion for kind, (_text, most, choose) in TRIALS.items() if (columns := choose(table))} if critical is not None else {}
        parts.append(f"Write the rows of {', '.join(table['name'] for table in portion)}.")
        properties = {}
        for table in portion:
            # Without a wish for a number, many more than asked for is a model that does not find an end.
            properties[f"rows of {table['name']}"] = {"type": "array", "items": row_schema(table, False), "minItems": 1, "maxItems": MAX_WISHED if wishes else size + size // 2 + 1}
            if critical is not None:
                for kind, (_text, most, fits) in KINDS.items():
                    if fits(table):
                        properties[f"{kind}: {table['name']}"] = {"type": "array", "items": row_schema(table, True), "maxItems": most * amount}
                if columns := typed(table):
                    # The type would make the model bend the value until it fits, so it is neither named nor enforced here.
                    names = [column["name"] for column in columns]
                    values = {"type": "array", "items": FREE, "minItems": 2 + many, "maxItems": 2 + many}
                    properties[f"as people write it: {table['name']}"] = {"type": "object", "properties": dict.fromkeys(names, values), "required": names, "additionalProperties": False}
        for name, (kind, table, columns, most) in offered.items():
            position, choice = {"type": "integer", "minimum": 1, "maximum": 999}, {"enum": [column["name"] for column in columns]}
            item = [position, choice, position] if kind == "second partner" else [choice, {"enum": [column["name"] for column in fields(table)[0]]}]
            properties[name] = {"type": "array", "items": {"type": "array", "prefixItems": item, "items": False, "minItems": len(item), "maxItems": len(item)}, "maxItems": most}
        answer = complete(instruction, "\n\n".join(parts), {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False})
        for table in portion:
            critical_rows = [row for kind in KINDS for row in answer.get(f"{kind}: {table['name']}", [])]
            dropped += add(table, answer[f"rows of {table['name']}"] + critical_rows, known)
            for name, values in answer.get(f"as people write it: {table['name']}", {}).items():
                column = next(column for column in table["columns"] if column["name"] == name)
                # From the most awkward one on; further ones of a column would only repeat the same mistake.
                found = [(table, name, value.strip(), effect) for value in reversed(values) if (effect := misfit(value.strip(), column))]
                unfit += found[:1 + many]
            for kind in TRIALS:
                found = [trial(kind, table, item, known) for item in answer.get(f"{kind}: {table['name']}", [])]
                trials += filter(None, found)
                dropped += found.count(None)
    # Last, so that no other row refers to one that the database refuses. Only then, because numbering needs numbers.
    changed: list[tuple[dict, str, str]] = []
    for table, name, value, effect in unfit:
        rows = known[table["name"]][start[table["name"]]:]
        lenders = [row for row in rows if row[name] is not None and not any(row is other for other, *_more in changed)] or rows
        if not lenders:
            continue
        row = lenders[len(changed) % len(lenders)]
        # What the database takes but changes stays in its row: a copy would look like a repetition.
        if effect == "refused":
            row = dict(row)
            if number := fields(table)[1]:
                row[number] = max(int(other[number]) for other in known[table["name"]]) + 1
            known[table["name"]].append(row)
        elif name in table["primaryKey"]:
            # Other rows may refer to it.
            continue
        changed.append((row, name, value))
        trials.append({"kind": "wrong type", "table": table["name"], "row": row, "values": {name: value}})
    for row, name, value in changed:
        row[name] = value
    return {name: rows[start[name]:] for name, rows in known.items()}, trials, dropped


def misfit(value: str, column: dict) -> str | None:
    """What PostgreSQL does with a value that the type cannot hold: "refused" or "changed"; None if it fits."""
    kind = column["type"]
    if kind in TEXT:
        return "refused" if column["length"] and len(value) > column["length"] else None
    if kind == "boolean":
        return None if value.casefold() in ("true", "false", "yes", "no", "ja", "nein", "1", "0") else "refused"
    if kind in ("date", "datetime", "time"):
        # Another notation of a full date or time is a matter of the form in which it is entered.
        day, time = r"\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[./]\s?\d{1,2}[./]\s?\d{2,4}|\d{1,2}\.? \w+ \d{4}|\w+ \d{1,2}, \d{4}", r"\d{1,2}[:.]\d{2}(:\d{2})?( ?(Uhr|h|[ap]m))?"
        return None if re.fullmatch({"date": day, "time": time, "datetime": f"({day}),? (um )?({time})"}[kind], value, re.IGNORECASE) else "refused"
    # So are a decimal comma, a currency and a unit.
    plain = re.sub(r"^[€$£]\s*|\s*[€$£%]$|\s+[^\W\d]+\.?$", "", value)
    plain = re.sub(r"\.(?=\d{3}\b)", "", plain) if "," in plain else plain
    plain = re.sub(r",-+$", "", plain).replace(",", ".")
    if kind == "decimal":
        return None if re.fullmatch(r"[+-]?\d+(\.\d+)?", plain) else "refused"
    if not re.fullmatch(r"[+-]?\d+", plain) or abs(int(plain)) > WHOLE[kind]:
        return None if re.fullmatch(r"[+-]?\d+\.0+", plain) else "refused"
    return None if str(int(plain)) == plain else "changed"


def trial(kind: str, table: dict, item: list, known: dict[str, list[dict]]) -> dict | None:
    """What is to be tried in the database; None if it points to nothing."""
    if kind == "calculated":
        name, source = item
        return None if name == source else {"kind": kind, "table": table["name"], "values": {name: None}, "against": source}
    position, name, other = item
    link = next(link for link in table["foreignKeys"] if link["columns"][0] == name)
    partners = known[link["references"]["table"]]
    if not (1 <= position <= len(known[table["name"]]) and 1 <= other <= len(partners)):
        return None
    row = known[table["name"]][position - 1]
    values = {column: partners[other - 1][target] for column, target in zip(link["columns"], link["references"]["columns"], strict=True)}
    return {"kind": kind, "table": table["name"], "key": {column: row[column] for column in table["primaryKey"]}, "values": values}


def summary(row: dict) -> str:
    return ", ".join(f"{name} {value}" for name, value in row.items() if value is not None)[:140]


def add(table: dict, answers: list[list], known: dict[str, list[dict]]) -> int:
    """Turn answers into rows of this table; returns how many pointed to a row that does not exist."""
    rows, (written, number), dropped = known[table["name"]], fields(table), 0
    links = table["foreignKeys"]
    optional = {column["name"] for column in table["columns"] if column["nullable"]}
    seen = [{name: value for name, value in row.items() if name != number} for row in rows]
    for answer in answers:
        row = {column["name"]: clean(value, column) for column, value in zip(written, answer[len(links):], strict=True)}
        for link, position in zip(links, answer, strict=False):
            # Rows are stored one after another, so a row can only refer to one before it.
            partners = known[link["references"]["table"]]
            if position is not None and not 1 <= position <= len(partners):
                if not set(link["columns"]) <= optional:
                    break
                position = None
            for column, target in zip(link["columns"], link["references"]["columns"], strict=True):
                row[column] = None if position is None else partners[position - 1][target]
        else:
            # The same row again says nothing, unlike two different rows with the same key.
            if row in seen:
                continue
            seen.append(dict(row))
            if number:
                # Items are numbered within what they belong to, everything else throughout.
                same = [int(other[number]) for other in rows if all(str(other[name]) == str(row[name]) for name in table["primaryKey"] if name != number)]
                row[number] = max(same, default=0) + 1
            rows.append({column["name"]: row[column["name"]] for column in table["columns"]})
            continue
        dropped += 1
    return dropped


def clean(value: object, column: dict) -> object:
    if value in ("None", "null", "NULL"):
        return None
    if column["type"] in ("date", "datetime") and isinstance(value, str) and re.fullmatch(f"{DATE}( {TIME})?", value):
        # February 30 is a slip of the model; rejected rows should only say something about the design.
        last = calendar.monthrange(int(value[:4]), int(value[5:7]))[1]
        return f"{value[:8]}{min(int(value[8:10]), last):02d}{value[10:]}"
    return value


if __name__ == "__main__":
    def column(name: str, kind: str = "varchar", nullable: bool = False) -> dict:
        return {"name": name, "type": kind, "length": None, "nullable": nullable}

    book = {"name": "book", "columns": [column("nr", "integer"), column("title")], "primaryKey": ["nr"], "foreignKeys": [], "uniques": []}
    loan = {"name": "loan", "columns": [column("book_nr", "integer"), column("day", "date"), column("next", "integer", True)], "primaryKey": ["book_nr"], "uniques": [],
            "foreignKeys": [{"columns": ["book_nr"], "references": {"table": "book", "columns": ["nr"]}}]}
    answer = {"rows of book": [["A"], ["A"]], "several values: book": [["B"]], "as people write it: book": {"nr": ["3", "0-1"]}, "as people write it: loan": {"day": ["2026-01-01", "1973"], "next": ["5", "6"]}, "calculated: loan": [["day", "next"], ["day", "day"]], "rows of loan": [[2, "2026-02-31", None], [9, "2026-01-01", None], [2, "2026-02-28", None], [2, "2026-03-01", 4]]}
    rows, trials, dropped = generate(lambda *_: answer, [loan, book], today="2026-04-01", size=3, critical=[])
    assert rows["book"] == [{"nr": 1, "title": "A"}, {"nr": 2, "title": "B"}, {"nr": "0-1", "title": "A"}] and dropped == 2
    assert trials[:2] == [{"kind": "calculated", "table": "loan", "values": {"day": None}, "against": "next"}, {"kind": "wrong type", "table": "book", "row": rows["book"][2], "values": {"nr": "0-1"}}]
    assert rows["loan"] == [{"book_nr": 2, "day": "2026-02-28", "next": None}, {"book_nr": 2, "day": "2026-03-01", "next": 4}, {"book_nr": 2, "day": "1973", "next": 4}]
    whole, money, code = column("n", "integer"), column("n", "decimal"), column("n", "char") | {"length": 2}
    assert [misfit(value, whole) for value in ("+49 641 3", "+490283737", "01067", "12a", "12,99 €", "99999999999", "34 Jahre", "7")] == ["refused", "changed", "changed", "refused", "refused", "refused", None, None]
    assert [misfit(value, money) for value in ("1.200,50 €", "20,-", "auf Anfrage")] == [None, None, "refused"] and misfit("Stück", code) == "refused"
    assert [misfit(value, column("d", "date")) for value in ("12.03.2001", "1973", "Mitte März")] == [None, "refused", "refused"]
    assert generate(lambda *_: {"rows of book": [["C"]]}, [book], today="2026-04-01", size=3, existing={"book": [{"nr": "7", "title": "A"}]})[0]["book"] == [{"nr": 8, "title": "C"}]
