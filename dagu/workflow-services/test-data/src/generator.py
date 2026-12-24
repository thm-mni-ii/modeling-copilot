"""Fill the tables of a relational schema with test data written by a language model.

The model plans how many rows of which kind each table gets and then writes the rows table by table. Everything that has to be
exact is left to code: the number of rows, artificial keys and the references between tables. The model only chooses among
existing rows, so an answer cannot point to nothing. Whether a row fits the design is decided by the database, not here.
"""
import calendar
import random

MAX_BATCH = 12
MAX_CHOICES = 40
MAX_ROWS = 60
DATE = "(19|20)[0-9]{2}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])"
TIME = "([01][0-9]|2[0-3]):[0-5][0-9]"
WHOLE = {"integer": 2**31 - 1, "bigint": 2**31 - 1, "smallint": 2**15 - 1}
# Everything else is written as text; the database converts and checks it.
VALUES = {**{name: {"type": "integer", "minimum": -limit, "maximum": limit} for name, limit in WHOLE.items()}, "decimal": {"type": "number"}, "boolean": {"type": "boolean"},
          "date": {"type": "string", "pattern": f"^{DATE}$"}, "time": {"type": "string", "pattern": f"^{TIME}$"},
          "datetime": {"type": "string", "pattern": f"^{DATE} {TIME}$"}}

PLAN = """You plan test data for a small relational database of a student project. Today is {today}. Another person writes the \
rows from your plan, one table at a time, and sees only your descriptions.
For every table give:
- "asked": what the wishes ask for or forbid in this table, in one sentence, or "nothing".
- "total": how many rows the table gets in total. A number in the wishes is binding. Otherwise use about {size} for a main table \
and a fitting number for the others.
- "groups": the total divided into groups of rows that have something in common. Use one group if nothing is special. If the wishes \
ask for some rows with a property, these rows are their own group and the remaining rows are another group without that property.
Each group has:
- "description": what the values in these rows are like, for example "loans that were due before today and are not returned yet: \
due date in the past weeks, return date empty". Repeat everything the wishes forbid.
- "for_each": the name of a referenced table if every one of its rows needs its own rows here, such as the items of each order. \
Otherwise null.
- "rows": the number of rows in the group, or for each row of the "for_each" table.
- "empty": the optional columns that have no value in any row of the group, such as the return date of loans that are not returned \
yet. All other columns get values in every row, so [] is right if nothing is missing.
If the wishes contain an SQL query, plan rows that match its conditions and rows that do not."""
EDGE = """
Before the groups give also:
- "awkward": one ordinary fact of this domain that is easily overlooked, for example two different people who have the same name, \
something that is still missing, or something that happens to the same thing a second time. It must really happen and be correct, \
and it must not contradict the wishes. Plan a small group of its own for it. Write "nothing" if the wishes leave no room."""
ROWS = """You write rows of test data for one table of a relational database. Today is {today}.
- Write realistic values as they would really be stored, in the language of the table names. Vary them; no placeholders, no numbering.
- Do exactly what the description of the rows says. Dates have to fit each other. What has already happened, \
such as an order or a return, is dated today or earlier. Vary the days between two dates.
- A field that ends with "→ table" chooses a row of that table by its number in the list. Choose so that the row makes sense."""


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


def describe(table: dict) -> str:
    columns = []
    for column in table["columns"]:
        links = [f"→ {key['references']['table']}" for key in table["foreignKeys"] if column["name"] in key["columns"]]
        kind = f"{column['type']}({column['length']})" if column["type"] == "char" and column["length"] else column["type"]
        columns.append(" ".join([column["name"], kind, *links, *(["optional"] if column["nullable"] else [])]))
    # The key is not mentioned: knowing it, the model avoided exactly the ordinary cases that a weak key cannot store.
    return f"{table['name']} ({', '.join(columns)})"


def request_text(task: str, wishes: str) -> str:
    return "".join(f"\n\n{title}:\n{text}" for title, text in (
        ("Task given to the students, for the setting only", task), ("Wishes for the test data", wishes)) if text)


def make_plan(complete, tables: list[dict], *, today: str, size: int, task: str = "", wishes: str = "") -> dict:
    def table_plan(table: dict) -> dict:
        parents = sorted({key["references"]["table"] for key in table["foreignKeys"]} - {table["name"]})
        group = {"description": {"type": "string", "minLength": 15, "maxLength": 300},
                 "for_each": {"enum": [*parents, None]}, "rows": {"type": "integer", "minimum": 1, "maximum": MAX_ROWS * 3}}
        if optional := [column["name"] for column in table["columns"] if column["nullable"]]:
            group["empty"] = {"type": "array", "items": {"enum": optional}, "maxItems": len(optional)}
        properties = {"asked": {"type": "string", "maxLength": 300}, "awkward": {"type": "string", "maxLength": 200},
                      "total": {"type": "integer", "minimum": 1, "maximum": MAX_ROWS * 3},
                      "groups": {"type": "array", "minItems": 1, "maxItems": 4, "items": {
                          "type": "object", "properties": group, "required": list(group), "additionalProperties": False}}}
        return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}
    names = [table["name"] for table in tables]
    schema = {"type": "object", "properties": {"setting": {"type": "string", "minLength": 15, "maxLength": 200}, **{table["name"]: table_plan(table) for table in tables}},
              "required": ["setting", *names], "additionalProperties": False}
    question = "Tables:\n" + "\n".join(map(describe, tables)) + request_text(task, wishes)
    plan = complete(PLAN.format(today=today, size=size) + EDGE, question, schema)
    for name in names:
        balance(plan[name], plan)
    return plan


def balance(table: dict, plan: dict) -> None:
    """Make the groups add up to the total: models get single numbers right more often than sums."""
    groups = table["groups"]
    for group in groups:
        # "8 for each employee" next to a total of 30 means 8 rows.
        if group["for_each"] and group["rows"] * plan[group["for_each"]]["total"] > 1.5 * table["total"]:
            group["for_each"] = None
    # A column that is empty everywhere is rarely meant; for the ordinary rows the writer decides again.
    ordinary = max(groups, key=lambda group: group["rows"])
    ordinary["open"] = [name for name in ordinary.get("empty", []) if all(name in group["empty"] for group in groups)]
    if len(groups) == 1 and ordinary["for_each"]:
        ordinary["rows"] = table["total"]
    if any(group["for_each"] for group in groups):
        return
    difference = table["total"] - sum(group["rows"] for group in groups)
    if difference > 0:
        max(groups, key=lambda group: group["rows"])["rows"] += difference
    while difference < 0:
        # The largest group is the ordinary one; small groups carry the special cases.
        largest = max(groups, key=lambda group: group["rows"])
        cut = min(-difference, max(1, largest["rows"] - 1))
        largest["rows"] -= cut
        difference += cut
        table["groups"] = groups = [group for group in groups if group["rows"]]


def fields(table: dict) -> tuple[dict, str | None]:
    """Columns the model writes, and the artificial key that code numbers."""
    linked = {name for key in table["foreignKeys"] for name in key["columns"]}
    own = [name for name in table["primaryKey"] if name not in linked]
    types = {column["name"]: column for column in table["columns"]}
    number = own[0] if len(own) == 1 and types[own[0]]["type"] in WHOLE else None
    return {name: column for name, column in types.items() if name not in linked and name != number}, number


def label(table: dict, row: dict) -> str:
    return ", ".join(f"{name}: {value}" for name, value in row.items() if value is not None)[:140]


def generate(complete, tables: list[dict], plan: dict, *, today: str, task: str = "", wishes: str = "", seed: int = 1,
             existing: dict | None = None) -> dict[str, list[dict]]:
    chance = random.Random(seed)
    result = {table["name"]: list((existing or {}).get(table["name"], [])) for table in tables}
    start = {name: len(rows) for name, rows in result.items()}
    by_name = {table["name"]: table for table in tables}
    for table in order(tables):
        written, number = fields(table)
        groups = plan[table["name"]]["groups"]
        for group in groups:
            batches = split(group, table, result, chance, by_name, start, len(groups) == 1)
            for fixed in batches:
                for _attempt in range(3):
                    rows = write(complete, table, by_name, result, about(group, groups), group, fixed, written, today, plan["setting"], request_text(task, wishes), chance)
                    repeated = []
                    for decided, row in zip(fixed, rows):
                        # Small models repeat themselves. The same row again says nothing, unlike two different rows with the same key.
                        if any(all(str(other[name]) == str(value) for name, value in row.items()) for other in result[table["name"]]):
                            repeated.append(decided)
                            continue
                        if number:
                            # Items are numbered within what they belong to, everything else throughout.
                            same = [int(other[number]) for other in result[table["name"]]
                                    if all(str(other[name]) == str(row[name]) for name in table["primaryKey"] if name != number)]
                            row[number] = max(same, default=0) + 1
                        result[table["name"]].append({column["name"]: row[column["name"]] for column in table["columns"]})
                    fixed = repeated
                    if not fixed:
                        break
    return {name: rows[start[name]:] for name, rows in result.items()}


def about(group: dict, groups: list[dict]) -> str:
    others = "".join(f"\n- {other['description']}" for other in groups if other is not group)
    return group["description"] + (f"\nOther rows are written separately, so write none like these:{others}" if others else "")


def split(group: dict, table: dict, result: dict, chance: random.Random, by_name: dict, start: dict, alone: bool) -> list[list[dict]]:
    """Batches of rows; each row is a dictionary of the foreign keys that are already decided."""
    decided: list[dict] = []
    keys = table["foreignKeys"]
    unique = [key for key in keys if set(key["columns"]) == set(table["primaryKey"]) or set(key["columns"]) in map(set, table.get("uniques", []))]
    if group["for_each"]:
        index = next(i for i, key in enumerate(keys) if key["references"]["table"] == group["for_each"])
        count = max(1, min(group["rows"], 10))
        name, before = group["for_each"], start[group["for_each"]]
        # Rows that were there before this run are only used if it adds none of their kind.
        parents = list(range(before if len(result[name]) > before else 0, len(result[name])))
        if alone:
            # Every referenced row gets one, the rest of the total is spread at random.
            chosen = parents + ([] if keys[index] in unique or not parents else chance.choices(parents, k=max(0, group["rows"] - len(parents))))
        else:
            chosen = parents * (1 if keys[index] in unique else count)
        decided = [{index: parent} for parent in sorted(chosen)]
        decided = decided[:MAX_ROWS * 5]
    else:
        decided = [{} for _ in range(min(group["rows"], MAX_ROWS * 3))]
    decided = [dict(row) for row in decided]
    for key in unique:
        # At most one row per referenced row; other tables with the same kind of link, such as subtypes, get different ones first.
        index, parent = keys.index(key), key["references"]["table"]
        if any(index in row for row in decided):
            continue
        parents = result[parent]
        def users(name: str) -> set:
            return {tuple(row[column] for column in other["columns"]) for other in by_name[name]["foreignKeys"] if other["references"] == key["references"]
                    and set(other["columns"]) == set(by_name[name]["primaryKey"]) for row in result[name]}
        taken = {tuple(row[column] for column in key["columns"]) for row in result[table["name"]]}
        elsewhere = set().union(*(users(name) for name in by_name if name != table["name"]))
        value = lambda row: tuple(row[column] for column in key["references"]["columns"])
        free = [i for i, row in enumerate(parents) if value(row) not in taken]
        free.sort(key=lambda i: value(parents[i]) in elsewhere)
        decided = decided[:len(free)]
        for row, position in zip(decided, free):
            row[index] = position
    return [decided[i:i + MAX_BATCH] for i in range(0, len(decided), MAX_BATCH)]


def real_day(value: str | None) -> str | None:
    """February 29 or 31 is a slip of the model; rejected rows should only say something about the design."""
    if value is None:
        return None
    last = calendar.monthrange(int(value[:4]), int(value[5:7]))[1]
    return f"{value[:8]}{min(int(value[8:10]), last):02d}{value[10:]}"


def write(complete, table: dict, by_name: dict, result: dict, description: str, group: dict, fixed: list[dict], written: dict,
          today: str, setting: str, request: str, chance: random.Random) -> list[dict]:
    keys, lists, choices, orders = table["foreignKeys"], [], {}, {}
    open_columns = group.get("open", [])
    empty = [name for name in group.get("empty", []) if name not in open_columns]
    for index, key in enumerate(keys):
        parent = key["references"]["table"]
        name = f"{'/'.join(key['columns'])} → {parent}"
        left_empty = any(column in empty for column in key["columns"])
        if parent not in orders:
            # One numbered list per table, even if two keys refer to it.
            same = [i for i, other in enumerate(keys) if other["references"]["table"] == parent]
            decided = {row[i] for row in fixed for i in same if i in row}
            if all(i in row for row in fixed for i in same):
                orders[parent] = sorted(decided)
            else:
                # Models tend to choose 1, 2, 3 ... in every column; in random order this still gives different pairs.
                drawn = chance.sample(range(len(result[parent])), min(len(result[parent]), MAX_CHOICES))
                orders[parent] = drawn + sorted(decided - set(drawn))
            if orders[parent]:
                lists.append(f"{parent}:\n" + "\n".join(f"{number}: {label(by_name[parent], result[parent][i])}" for number, i in enumerate(orders[parent], 1)))
        offered = orders[parent]
        choices[index] = (name, offered, left_empty)
    items = []
    for row in fixed:
        properties = {}
        for index, (name, offered, left_empty) in choices.items():
            allowed = [offered.index(row[index]) + 1] if index in row else list(range(1, len(offered) + 1))
            properties[name] = {"enum": [None] if left_empty and index not in row or not allowed else allowed}
        for name, column in written.items():
            value = VALUES.get(column["type"], {"type": "string", "minLength": 1, "maxLength": 100})
            properties[name] = {"type": "null"} if name in empty else {"anyOf": [value, {"type": "null"}]} if name in open_columns else value
        items.append({"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False})
    if not items:
        return []
    if items[0]["properties"] and any(len(choices[i][1]) != 1 for i in choices) or written:
        used = [label(table, {name: row[name] for name in written if written[name]["type"] in ("varchar", "char")}) for row in result[table["name"]][-30:]]
        used = [text for text in used if text]
        question = (f"Setting: {setting}\nTable: {describe(table)}\nWrite {len(items)} rows. {description}{request}"
                    + "".join(f"\n\nRows of {entry}" for entry in lists) + ("\n\nAlready there, do not repeat:\n" + "\n".join(used) if used else ""))
        same = all(item == items[0] for item in items)
        schema = {"type": "array", **({"items": items[0], "minItems": len(items), "maxItems": len(items)} if same else {"prefixItems": items})}
        answers = complete(ROWS.format(today=today), question, schema)
    else:
        answers = [{name: item["properties"][name]["enum"][0] for name in item["properties"]} for item in items]
    rows = []
    for answer in answers:
        # Models sometimes spell out a missing value.
        answer = {name: None if name in written and written[name]["nullable"] and value in ("None", "null", "NULL") else value for name, value in answer.items()}
        row = {name: real_day(answer[name]) if column["type"] in ("date", "datetime") else answer[name] for name, column in written.items()}
        for index, key in enumerate(keys):
            chosen = answer[choices[index][0]]
            parent = None if chosen is None else result[key["references"]["table"]][choices[index][1][chosen - 1]]
            for column, target in zip(key["columns"], key["references"]["columns"]):
                row[column] = None if parent is None else parent[target]
        rows.append(row)
    return rows
