"""Apply the changes a person made to a derived schema, and keep keys and references consistent."""
import re

TYPES = ("varchar", "char", "integer", "decimal", "boolean", "date", "time", "datetime")
DETAILS = ("type", "length", "precision", "scale")
# PostgreSQL cuts longer names without an error.
MAX_NAME_BYTES = 63


def by_name(items: list[dict], what: str) -> dict[str, dict]:
    result = {item["name"]: item for item in items}
    if len(result) != len(items):
        raise ValueError(f"the review names a {what} twice")
    return result


def new_name(value: object, taken: set[str], place: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"\w+", value) or len(value.encode("utf-8")) > MAX_NAME_BYTES:
        raise ValueError(f"{place}: '{value}' is no valid name; use letters, digits and underscores, at most {MAX_NAME_BYTES} bytes")
    if value.casefold() in taken:
        raise ValueError(f"{place}: the name '{value}' is used twice")
    taken.add(value.casefold())
    return value


def number(value: object, low: int, high: int, what: str) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{what} must be a whole number from {low} to {high}")
    return value


def column_details(change: dict, place: str) -> dict:
    kind = change["type"]
    if kind not in TYPES:
        raise ValueError(f"{place}: unknown type {kind}")
    details = {"type": kind}
    if kind in ("varchar", "char"):
        # MySQL allows at most 255 characters for CHAR.
        details["length"] = number(change.get("length"), 1, 255 if kind == "char" else 10_000, f"{place}: the length")
    if kind == "decimal":
        details["precision"] = number(change.get("precision"), 1, 38, f"{place}: the number of digits")
        # MySQL allows at most 30 decimal places.
        details["scale"] = number(change.get("scale"), 0, min(30, details["precision"]), f"{place}: the number of decimal places")
    return details


def apply_review(tables: list[dict], review: list[dict]) -> list[dict]:
    """The review holds every table and column under its derived name, with all values as confirmed."""
    changes = by_name(review, "table")
    if set(changes) != {table["name"] for table in tables}:
        raise ValueError("the review does not belong to this schema")
    names, columns_of, taken = {}, {}, set()
    for table in tables:
        change = changes[table["name"]]
        names[table["name"]] = new_name(change["newName"], taken, table["name"])
        columns_of[table["name"]] = by_name(change["columns"], "column")
        if set(columns_of[table["name"]]) != {column["name"] for column in table["columns"]}:
            raise ValueError(f"{table['name']}: the review does not belong to this schema")
    referenced = {(key["references"]["table"], tuple(key["references"]["columns"])) for table in tables for key in table["foreignKeys"]}

    renamed, result = {}, []
    for table in tables:
        edits, taken = columns_of[table["name"]], set()
        old_key = table["primaryKey"]
        old_is_referenced = (table["name"], tuple(old_key)) in referenced
        key = [column["name"] for column in table["columns"] if edits[column["name"]]["key"] is True]
        if not key:
            raise ValueError(f"{table['name']} needs at least one key column")
        linked = {name for link in table["foreignKeys"] for name in link["columns"]}
        columns = []
        for column in table["columns"]:
            edit = edits[column["name"]]
            if column["technical"] and column["name"] not in {*key, *linked} and not old_is_referenced:
                # The technical column only existed because no key was known.
                continue
            place = f"{table['name']}.{column['name']}"
            fixed = column["typeSource"] in ("technical", "reference")
            columns.append({**{name: value for name, value in column.items() if name not in DETAILS},
                            **({"type": column["type"]} if fixed else column_details(edit, place)),
                            "name": new_name(edit["newName"], taken, place),
                            "nullable": edit["nullable"] is not False and column["name"] not in key and (not column["technical"] or column["name"] in linked)})
            renamed[table["name"], column["name"]] = columns[-1]["name"]
        uniques = [names for names in table["uniques"] if set(names) != set(key)]
        if set(key) != set(old_key) and old_is_referenced and old_key not in uniques:
            # Foreign keys still point to the former key, so it has to stay unique.
            uniques.append(old_key)
        # Generated numbers come first, as MySQL requires for a key of several columns.
        technical = {column["name"] for column in table["columns"] if column["technical"]}
        result.append({**table, "columns": columns, "primaryKey": sorted(key, key=lambda name: name not in technical), "uniques": uniques})

    for table in result:
        old = table["name"]
        table["primaryKey"] = [renamed[old, name] for name in table["primaryKey"]]
        table["uniques"] = [[renamed[old, name] for name in group] for group in table["uniques"]]
        table["foreignKeys"] = [
            {**key, "columns": [renamed[old, name] for name in key["columns"]],
             "references": {"table": names[key["references"]["table"]],
                            "columns": [renamed[key["references"]["table"], name] for name in key["references"]["columns"]]}}
            for key in table["foreignKeys"]]
    for table in result:
        table["name"] = names[table["name"]]
    follow_references(result)
    return result


def follow_references(tables: list[dict]) -> None:
    """Give each foreign key column the type of the column it refers to, also across several tables."""
    columns = {(table["name"], column["name"]): column for table in tables for column in table["columns"]}
    links = [(columns[table["name"], name], columns[key["references"]["table"], target])
             for table in tables for key in table["foreignKeys"] for name, target in zip(key["columns"], key["references"]["columns"])]
    details = lambda column: {name: column[name] for name in DETAILS if name in column}
    for _round in tables:
        for column, target in links:
            if details(column) != details(target):
                for name in DETAILS:
                    column.pop(name, None)
                column.update(details(target))
    for column, target in links:
        if details(column) != details(target):
            raise ValueError(f"{column['name']} refers to columns with different types; give them the same type")
