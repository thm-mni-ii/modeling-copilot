"""Say for each finding what it goes against, why, and what found it.

Kept apart from observation and situation: people who are meant to find the weakness themselves must not see it.
"""
from structure import columns_of, foreign_columns, labels, title

NAMES = {"1NF": "First normal form (1NF)", "2NF": "Second normal form (2NF)", "3NF": "Third normal form (3NF)", "BCNF": "Boyce-Codd normal form (BCNF)"}
OWN_RULE = "Own rule of thumb, not an established method: "


def suspicion(item: dict, table: dict) -> tuple[str, str, str]:
    """What the finding would go against, why, and the rule that raised it."""
    entry, columns, foreign, key = title(table), columns_of(table, item["columns"]), foreign_columns(table), set(table["primaryKey"])
    details, only_foreign = labels(columns), set(item["columns"]) <= foreign
    if item["test"] == "store_two_things":
        return ("The key has to tell all entries apart. This is no normal form; the table can even be in BCNF.",
                f"The key of {entry} is {', '.join(column['name'] for column in columns)}. A second, different entry with the same values cannot be stored.",
                "the key consists only of foreign keys, although the table has further columns." if only_foreign
                else "the key contains no number or code, judged by types and column names, and no date next to a foreign key.")
    if item["test"] == "split_field":
        return ("Possibly the first normal form (1NF): one value per field.", f"If {details} holds several values, they cannot be used one by one.",
                "values are split at separators and compared by their form." if item["origin"] == "data" else "the column name sounds like several values.")
    if item["test"] == "add_value":
        return ("One column per kind of value. Strictly this is no normal form, although it is often counted as 1NF.",
                f"{details} hold the same kind of value, so their number is fixed by the table.", "column names differ only in a number.")
    if item["test"] == "store_alone" and only_foreign:
        return ("Every thing can be stored on its own. This is no normal form.", f"{details} is required, so an entry of {entry} without it is not possible.",
                "a foreign key of an entity is required and not part of its key.")
    form = "2NF" if key & set(item["columns"]) else "3NF"
    if item["origin"] == "data":
        return (f"Possibly the {NAMES[form][0].lower()}{NAMES[form][1:]}.", f"If {labels(columns[:1])} always determines the others, the same facts are stored several times.",
                "repeated values are compared with the other columns of their rows.")
    return (f"Possibly the {NAMES[form][0].lower()}{NAMES[form][1:]}.", f"If one of {details} determines the others, the same facts are stored several times. Names alone cannot show this.",
            "column names begin alike or with the name of another table.")


def explain(item: dict, table: dict, violations: list[dict]) -> dict:
    against, reason, rule = suspicion(item, table)
    kind, method, evidence = "heuristic", OWN_RULE + rule, item["evidence"]
    names = set(item["columns"])
    dependency = item["test"] in ("change_fact", "store_alone", "delete_one")
    proof = next((violation for violation in violations if names & set(violation["dependents"])
                  and (set(violation["determinant"]) <= names if dependency else item["test"] == "split_field" and violation["form"] == "1NF")), None)
    if proof and item["status"] != "not_observed":
        kind, against, reason = "normal_form", f"{NAMES[proof['form']]}, if the dependency always holds." if dependency else NAMES[proof["form"]], proof["reason"]
        if dependency or item["origin"] == "structure":
            method += f" Then: {proof['method']}"
    elif evidence and item["status"] == "confirmed" and (not evidence["rejected"] or (evidence["rows"] and item["test"] != "store_two_things")):
        method += " Then: comparison of the stored rows."
    if evidence and evidence["rejected"]:
        kind = "database" if kind == "heuristic" else kind
        method += " Then: PostgreSQL rejected a row; its error message was assigned to this finding."
    if item["status"] == "not_observed":
        method += " The rows do not show the consequence."
    return {"kind": kind, "violates": against, "reason": reason, "method": method}
