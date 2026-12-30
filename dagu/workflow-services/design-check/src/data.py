"""Check the suspicions of the structure against stored and rejected rows, and add what only the rows reveal."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import re

from structure import TEXT, columns_of, finding, foreign_columns, in_order, labels, title

SEPARATOR = re.compile(r"\s*[,;/|\n]\s*")
DECIMAL_COMMA = re.compile(r"[+-]?\d+,\d+")
# Two repeated values can agree by chance more easily than two different pairs of them.
MIN_REPEATED = 2
MAX_EVIDENCE = 20

# PostgreSQL's own words; the API stores them unchanged (user_databases.py, _message).
DUPLICATE = re.compile(r"duplicate key value .*?Key \((?P<columns>.*?)\)=\((?P<values>.*)\) already exists", re.DOTALL)
MISSING = re.compile(r'null value in column "(?P<column>.*?)" of relation ')
REFERENCE = re.compile(r'violates foreign key constraint .*?Key \((?P<columns>.*?)\)=\((?P<values>.*)\) is not present in table "(?P<table>.*?)"', re.DOTALL)
FORMAT = re.compile(r'invalid input syntax for type .*?: "(?P<value>.*)"', re.DOTALL)


def text(value: object) -> str | None:
    """Generated values are JSON, stored ones are text as PostgreSQL writes it."""
    if value is None:
        return None
    if isinstance(value, bool) or value in ("t", "f", "true", "false"):
        return "t" if value in (True, "t", "true") else "f"
    plain = str(value).rstrip()
    try:
        number = Decimal(plain)
        # Leading zeros belong to codes, not to numbers.
        return plain if not number.is_finite() or re.match(r"[+-]?0\d", plain) else f"{number.normalize():f}"
    except InvalidOperation:
        return plain


def names_in(columns: str) -> list[str]:
    return [name.strip('"') for name in columns.split(", ")]


def matches(row: dict, columns: list[str], values: str) -> bool:
    return [text(value) for value in values.split(", ")] == [text(row.get(name)) for name in columns] or ", ".join(str(row.get(name)) for name in columns) == values


def confirm(item: dict, message: str, rows: list[dict], rejected: list[int] | None = None) -> None:
    item["status"] = "confirmed"
    item["evidence"] = {"message": message, "rows": rows[:MAX_EVIDENCE], "rejected": (rejected or [])[:MAX_EVIDENCE]}


class DataCheck:
    def __init__(self, tables: list[dict], rows: dict[str, list[dict]], rejected: list[dict], suspicions: list[dict]):
        self.tables = {table["name"]: table for table in tables}
        self.rows, self.rejected, self.findings = rows, rejected, suspicions
        self.rejections = [{"index": index, "cause": "other", "findingId": None, "followsFrom": None} for index in range(len(rejected))]

    def has_columns(self, table: str, names: list[str]) -> bool:
        """A person may have changed the tables since the schema was confirmed."""
        return all(set(names) <= set(row) for row in self.rows[table][:1])

    # Stored rows

    def dependency(self, table: str, determinants: list[str], candidates: list[str]) -> tuple[str, list[str], dict[str, list[dict]]] | None:
        """The column whose repeated values always come with the same other values: (column, dependent columns, rows by value)."""
        best = None
        for name in determinants:
            groups = defaultdict(list)
            for row in self.rows[table]:
                if row[name] is not None:
                    groups[row[name]].append(row)
            dependents = [other for other in candidates if other != name and self.agree(groups, other)
                          and len({rows[0][other] for rows in groups.values()} - {None}) > 1]
            if dependents and (best is None or len(dependents) > len(best[1])):
                best = name, dependents, groups
        return best

    @staticmethod
    def agree(groups: dict[str, list[dict]], column: str) -> bool:
        """Whether repeated values come with one value of this column. A missing one says nothing about it."""
        told = [[row[column] for row in rows if row[column] is not None] for rows in groups.values()]
        repeated = [values for values in told if len(values) > 1]
        return len(repeated) >= MIN_REPEATED and all(len(set(values)) == 1 for values in repeated)

    def lists(self, table: str, column: str) -> tuple[list[dict], bool] | None:
        """Rows with several values in one field, and whether they are certain. Equally many parts everywhere are a format, not a list."""
        filled = [(row, str(row[column])) for row in self.rows[table] if row[column] is not None and "://" not in str(row[column])]
        split = [(row, value, [part for part in SEPARATOR.split(value.strip()) if part]) for row, value in filled]
        longest = max((len(parts) for _row, _value, parts in split), default=0)
        counted = [(row, [value] if longest < 3 and DECIMAL_COMMA.fullmatch(value) else parts) for row, value, parts in split]
        several = [(row, parts) for row, parts in counted if len(parts) > 1]
        if not several or len({len(parts) for _row, parts in counted}) == 1:
            return None
        # Two words may be a phrase, but values that change places between the rows are entries of a list.
        places = defaultdict(set)
        for _row, parts in counted:
            for place, part in enumerate(dict.fromkeys(parts)):
                places[part].add(place)
        moving = sum(len(found) > 1 for found in places.values())
        return [row for row, _parts in several], moving >= MIN_REPEATED or all(self.alike(parts) for _row, parts in several)

    @staticmethod
    def alike(parts: list[str]) -> bool:
        """Numbers, codes or addresses of the same form, or at least three short words; two words may just be a phrase."""
        shapes = {re.sub(r"a( a)+", "a", re.sub(r"\d+", "9", re.sub(r"[^\W\d_]+", "a", part))) for part in parts}
        return len(shapes) == 1 and all(len(part.split()) <= 3 for part in parts) and (len(parts) > 2 or re.search(r"[9@]", next(iter(shapes))) is not None)

    def verify(self, item: dict) -> None:
        table, names = self.tables[item["table"]], item["columns"]
        rows = self.rows.get(item["table"], [])
        if not rows or not self.has_columns(item["table"], names):
            return
        foreign, key = foreign_columns(table), set(table["primaryKey"])
        if item["test"] == "split_field":
            if found := self.lists(item["table"], names[0]):
                confirm(item, f"{len(found[0])} rows hold several values in this field.", found[0])
        elif item["test"] == "add_value":
            if full := [row for row in rows if all(row[name] is not None for name in names)]:
                confirm(item, f"{len(full)} rows use all {len(names)} columns; one more value has no place.", full)
        elif item["test"] in ("change_fact", "store_alone", "delete_one") and not set(names) <= foreign:
            found = self.dependency(item["table"], names, [name for name in names if name not in foreign | key])
            if not found:
                return
            name, dependents, groups = found
            thing = f"{labels(columns_of(table, [name]))} always comes with the same {labels(columns_of(table, dependents))}"
            if item["test"] == "change_fact":
                most = max(groups.values(), key=len)
                confirm(item, f"{thing}. To change this for {most[0][name]}, {len(most)} rows have to change.", most)
            elif item["test"] == "store_alone":
                confirm(item, f"{thing}, but it cannot be stored without {labels(columns_of(table, [other for other in table['primaryKey'] if other not in names]))}.", [])
            elif single := [group[0] for group in groups.values() if len(group) == 1]:
                confirm(item, f"{thing}. For {len(single)} of them, deleting one row deletes everything known about it.", single)

    # Rejected rows

    def suspicion(self, test: str, table: str, columns: list[str]) -> dict | None:
        return next((item for item in self.findings if item["test"] == test and item["table"] == table and set(columns) <= set(item["columns"])), None)

    def explain(self, index: int) -> None:
        entry, result = self.rejected[index], self.rejections[index]
        table, values, error = self.tables.get(entry["table"]), entry["values"], entry["error"]
        if table is None:
            return
        item, message, rows = None, "", []
        if match := DUPLICATE.search(error):
            result["cause"] = "duplicate"
            columns = names_in(match["columns"])
            rows = [row for row in self.rows.get(entry["table"], []) if matches(row, columns, match["values"])]
            others = [name for name in values if name not in columns]
            # The same thing twice is no loss; only a different one shows that the key does not identify.
            if rows and any(text(rows[0].get(name)) != text(values[name]) for name in others):
                item = self.suspicion("store_two_things", entry["table"], columns) if set(columns) == set(table["primaryKey"]) else None
                message = f"A different entry with the same {labels(columns_of(table, columns))} was not accepted."
        elif match := MISSING.search(error):
            result["cause"] = "missing"
            column = match["column"]
            item = self.suspicion("store_alone", entry["table"], [column]) or next(
                (found for found in self.findings if found["test"] == "store_alone" and found["table"] == entry["table"] and column in table["primaryKey"]
                 and column not in found["columns"] and all(values.get(name) is not None for name in found["columns"])), None)
            message = f"An entry without {labels(columns_of(table, [column]))} was not accepted."
        elif match := REFERENCE.search(error):
            result["cause"] = "reference"
            link = next((key for key in table["foreignKeys"] if key["columns"] == names_in(match["columns"])), None)
            if link:
                # Its partner was rejected first, so this row says nothing new.
                result["followsFrom"] = next((other for other, earlier in enumerate(self.rejected) if other != index and earlier["table"] == match["table"]
                                              and matches(earlier["values"], link["references"]["columns"], match["values"])), None)
        elif match := FORMAT.search(error):
            result["cause"] = "format"
            column = next((name for name, value in values.items() if value is not None and str(value) == match["value"]), None)
            parts = [part for part in SEPARATOR.split(match["value"].strip()) if part]
            if column and len(parts) > 1 and self.alike(parts) and not DECIMAL_COMMA.fullmatch(match["value"].strip()):
                item = self.suspicion("split_field", entry["table"], [column]) or self.add_list(table, column)
                message = f"Several values for {labels(columns_of(table, [column]))} were not accepted."
        if item is None:
            return
        result["findingId"] = item["id"]
        evidence = item["evidence"]
        if evidence is None:
            confirm(item, message, rows, [index])
        elif len(evidence["rejected"]) < MAX_EVIDENCE:
            evidence["rejected"].append(index)
            evidence["rows"] += [row for row in rows if row not in evidence["rows"]][:MAX_EVIDENCE - len(evidence["rows"])]

    # What the structure did not suggest

    def add_list(self, table: dict, column: str) -> dict:
        name = labels(columns_of(table, [column]))
        self.findings.append(finding("split_field", table, [column], f"{name} holds several values in one field.",
                                     f"Some entries of {title(table)} have several values for {name}, others only one.", origin="data"))
        return self.findings[-1]

    def discover(self, table: dict) -> None:
        name, foreign, key = table["name"], foreign_columns(table), table["primaryKey"]
        if not self.rows.get(name) or not self.has_columns(name, [column["name"] for column in table["columns"]]):
            return
        for column in table["columns"]:
            if column["type"] in TEXT and column["name"] not in foreign and not self.suspicion("split_field", name, [column["name"]]):
                if found := self.lists(name, column["name"]):
                    item, message = self.add_list(table, column["name"]), f"{len(found[0])} rows hold several values in this field."
                    confirm(item, message, found[0])
                    item["status"] = "confirmed" if found[1] else "suspected"
        determinants = [column["name"] for column in table["columns"] if [column["name"]] != key and not column["technical"] and column["type"] in (*TEXT, "integer")]
        candidates = [column["name"] for column in table["columns"] if column["name"] not in foreign | set(key) and not column["technical"] and column["type"] != "boolean"]
        for determinant in determinants:
            open_columns = [other for other in candidates if not self.suspicion("change_fact", name, [determinant, other])]
            found = self.dependency(name, [determinant], open_columns)
            if not found:
                continue
            _name, dependents, groups = found
            source, target = labels(columns_of(table, [determinant])), labels(columns_of(table, dependents))
            most = max(groups.values(), key=len)
            # Equal values can be a coincidence. The situation asks for the counterexample, so that new rows can clear it up.
            item = finding("change_fact", table, [determinant, *dependents], f"In these rows, {source} always comes with the same {target}. This may be a coincidence.",
                           f"The same {source} occurs again in {title(table)}, with a different {target}.", origin="data")
            item["evidence"] = {"message": f"{most[0][determinant]} occurs in {len(most)} rows.", "rows": most[:MAX_EVIDENCE], "rejected": []}
            self.findings.append(item)

    def run(self) -> tuple[list[dict], list[dict]]:
        for item in list(self.findings):
            self.verify(item)
        for table in self.tables.values():
            self.discover(table)
        for index in range(len(self.rejected)):
            self.explain(index)
        for item in self.findings:
            if item["origin"] == "structure" and item["status"] == "suspected":
                item["status"] = "not_observed"
        return in_order(self.findings), self.rejections
