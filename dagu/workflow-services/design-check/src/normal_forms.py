"""Compute the normal form of a table up to BCNF from its functional dependencies.

Only keys are certain dependencies. Rows can refute any other one, but never prove it, so a result always reads
"at most this form, if these dependencies hold". Without rows, nothing but the keys is known and no form is given.
"""
from collections import Counter, defaultdict
from itertools import combinations
from math import comb

from structure import TEXT, columns_of

FORMS = ("1NF", "2NF", "3NF", "BCNF")
# The highest form that is left once a form is violated.
BELOW = {"1NF": "none", "2NF": "1NF", "3NF": "2NF", "BCNF": "3NF"}
# shortcut: longer determinants are not searched, raise this once a design with a key of four or more columns needs it.
MAX_DETERMINANT = 2
# One repeated value shows nothing about the others.
MIN_REPEATED = 2
# Highest probability that independent columns would agree like this; chosen on synthetic tables with known dependencies.
MAX_CHANCE = 0.1
MAX_ROWS = 20
# shortcut: columns that all determine each other have exponentially many keys, stop far above any real design.
MAX_KEYS = 1_000

Dependency = tuple[frozenset[str], str]


def closure(columns: frozenset[str], dependencies: list[Dependency]) -> frozenset[str]:
    """Attribute closure: everything these columns determine."""
    known, grown = set(columns), True
    while grown:
        found = {dependent for determinant, dependent in dependencies if determinant <= known} - known
        known |= found
        grown = bool(found)
    return frozenset(known)


def candidate_keys(columns: frozenset[str], dependencies: list[Dependency]) -> list[frozenset[str]]:
    """All minimal keys: reduce one key, then exchange parts of each key along the dependencies until no new key appears."""
    def reduced(key: frozenset[str]) -> frozenset[str]:
        for column in sorted(key):
            if closure(key - {column}, dependencies) == columns:
                key -= {column}
        return key

    keys = [reduced(columns)]
    for key in keys:
        for determinant, dependent in dependencies:
            other = determinant | (key - {dependent})
            if len(keys) < MAX_KEYS and not any(known <= other for known in keys):
                keys.append(reduced(other))
    return keys


def declared_keys(table: dict) -> list[frozenset[str]]:
    """PostgreSQL accepts several empty values in a unique column, so only required columns identify a row."""
    nullable = {column["name"] for column in table["columns"] if column["nullable"]}
    return [frozenset(key) for key in (table["primaryKey"], *table["uniques"]) if key and (key == table["primaryKey"] or not nullable & set(key))]


def chance(groups: list[list[dict]], dependent: str) -> float:
    """Probability that repeated determinants come with equal dependents although both have nothing to do with each other."""
    counts = Counter(row[dependent] for group in groups for row in group)
    equal = sum((count / counts.total()) ** 2 for count in counts.values())
    return equal ** sum(len(group) - 1 for group in groups)


def search_rows(table: dict, rows: list[dict], keys: list[frozenset[str]]) -> tuple[dict[Dependency, list[dict]], int, bool]:
    """Minimal dependencies that repeated values support, with rows that show them; the number left open; whether the rows suffice for a verdict."""
    determinants = [column["name"] for column in table["columns"] if column["type"] in (*TEXT, "integer") or column["name"] in table["primaryKey"]]
    # Two values are shared by chance too easily.
    dependents = [column["name"] for column in table["columns"] if column["type"] != "boolean"]
    supported: dict[Dependency, list[dict]] = {}
    settled: dict[str, list[frozenset[str]]] = defaultdict(list)
    undecided, refuted, weak = 0, False, False
    for size in range(1, MAX_DETERMINANT + 1):
        # There are many pairs, so some would always agree by chance.
        limit = MAX_CHANCE if size == 1 else MAX_CHANCE / max(1, comb(len(determinants), size))
        for names in combinations(determinants, size):
            determinant = frozenset(names)
            if any(key <= determinant for key in keys):
                continue
            groups = defaultdict(list)
            for row in rows:
                if all(row[name] is not None for name in names):
                    groups[tuple(row[name] for name in names)].append(row)
            for dependent in dependents:
                if dependent in determinant or any(smaller < determinant for smaller in settled[dependent]):
                    continue
                # A missing value neither shows nor refutes what belongs together.
                told = [rows_told for group in groups.values() if (rows_told := [row for row in group if row[dependent] is not None])]
                repeated = [group for group in told if len(group) > 1]
                if any(len({row[dependent] for row in group}) > 1 for group in repeated):
                    refuted = True
                    continue
                settled[dependent].append(determinant)
                if len(repeated) >= MIN_REPEATED and chance(told, dependent) <= limit:
                    supported[determinant, dependent] = max(repeated, key=len)[:MAX_ROWS]
                else:
                    undecided += 1
                    # It holds wherever it could fail, only too rarely to count.
                    weak = weak or (size == 1 and bool(repeated) and len({group[0][dependent] for group in told}) > 1)
    return supported, undecided, bool(supported) or (refuted and not weak)


def violated_form(determinant: frozenset[str], dependent: str, keys: list[frozenset[str]], dependencies: list[Dependency]) -> str | None:
    if any(key <= determinant for key in keys):
        return None
    if any(dependent in key for key in keys):
        return "BCNF"
    parts = (closure(key - {column}, dependencies) for key in keys for column in key)
    return "2NF" if any(determinant <= part for part in parts) else "3NF"


def analyze(table: dict, rows: list[dict], findings: list[dict]) -> dict:
    order = [column["name"] for column in table["columns"]]
    columns = frozenset(order)

    def listed(names: frozenset[str] | set[str]) -> list[str]:
        return sorted(names, key=order.index)

    def text(names: frozenset[str] | set[str]) -> str:
        return ", ".join(listed(names))

    known = declared_keys(table)
    rows = rows if rows and columns <= set(rows[0]) else []
    supported, undecided, sufficient = search_rows(table, rows, known)
    dependencies: list[Dependency] = [(key, column) for key in known for column in listed(columns - key)] + list(supported)
    keys = candidate_keys(columns, dependencies)

    def violation(form: str, determinant: list[str], dependents: list[str], reason: str, method: str, shown: list[dict]) -> dict:
        names = [*determinant, *dependents]
        return {"id": f"{form}:{table['name']}:{','.join(determinant)}>{','.join(dependents)}", "form": form, "determinant": determinant, "dependents": dependents,
                "elementIds": list(dict.fromkeys([table["elementId"], *(column["elementId"] for column in columns_of(table, names))])),
                "reason": reason, "method": method, "rows": shown}

    violations = []
    for item in findings:
        # Only stored rows count; a rejected list never became part of the table.
        if item["table"] == table["name"] and item["test"] == "split_field" and item["status"] == "confirmed" and item["evidence"]["rows"]:
            violations.append(violation("1NF", [], item["columns"], f"A field of {', '.join(item['columns'])} holds several values, but 1NF allows only one.",
                                        "Approximation: values are split at separators and compared by their form.", item["evidence"]["rows"]))
    grouped: dict[tuple[str, frozenset[str]], list[str]] = defaultdict(list)
    for determinant, dependent in supported:
        if form := violated_form(determinant, dependent, keys, dependencies):
            grouped[form, determinant].append(dependent)
    for (form, determinant), dependents in grouped.items():
        source, target = text(determinant), text(set(dependents))
        if form == "2NF":
            key = next((key for key in keys if determinant < key), None)
            reason = (f"{target} depends on {source}, which is only a part of the key ({text(key)})." if key
                      else f"{target} depends on {source}, which a part of a key already determines.")
        elif form == "3NF":
            reason = f"{target} belongs to no key and depends on {source}, which is not a key."
        else:
            reason = f"{target} belongs to a key, but depends on {source}, which is not a key."
        # A key seen only in the rows may be a coincidence, and then the violation is a more basic one.
        declared = {strict for dependent in dependents if (strict := violated_form(determinant, dependent, known, dependencies))} if known else set()
        if form == "BCNF" and (basic := declared - {form}):
            reason += f" That key is only seen in the rows. By the declared keys alone, this violates {min(basic, key=FORMS.index)}."
        violations.append(violation(form, listed(determinant), listed(set(dependents)), reason,
                                    "Level-wise search for functional dependencies in the rows, then attribute closure, candidate keys and the definition of the form.",
                                    supported[determinant, dependents[0]]))
    violations.sort(key=lambda item: FORMS.index(item["form"]))

    if violations:
        highest = BELOW[violations[0]["form"]]
    else:
        # Rows without repeated values, or with too few of them, have tested nothing.
        highest = "BCNF" if sufficient else None
    by_determinant: dict[frozenset[str], list[str]] = defaultdict(list)
    for determinant, dependent in supported:
        by_determinant[determinant].append(dependent)
    return {"table": table["name"], "highest": highest, "candidateKeys": [listed(key) for key in keys],
            "dependencies": [{"determinant": listed(key), "dependents": listed(columns - key), "origin": "schema"} for key in known if columns - key]
            + [{"determinant": listed(key), "dependents": listed(set(dependents)), "origin": "rows"} for key, dependents in by_determinant.items()],
            "undecided": undecided, "violations": violations}
