"""Find where a relational schema may reach its limits, before it holds any rows.

A finding here is only a suspicion. It names an everyday situation that would settle it; whoever writes the data
decides whether that situation is ordinary, and the rows decide whether the consequence occurs.
"""
import re

# Generic tests in the order in which they become relevant for a person.
TESTS = ("store_two_things", "split_field", "add_value", "change_fact", "store_alone", "delete_one")
TEXT = ("varchar", "char")
# Short English words need a boundary (order no, customerId), or piano and Kleid would count as well.
IDENTIFIER = re.compile(r"(?i:nr|nummer|number|code|kennung|kennzeichen|kürzel|schlüssel|isbn|issn|iban|uuid)\W*$"
                        r"|(?:^|[\W_])(?i:no|id|key|ean|sku|vin)\W*$|(?<=[a-zäöüß])(?:No|Id|ID|Key)\W*$")
SEVERAL = re.compile(r"\w\s*[/,;&+]\s*\w|\b(?:und|and)\b|(?:liste|list)$", re.IGNORECASE)
NUMBERED = re.compile(r"(.*?\D)[\s_.-]*(\d+)")
# Shorter beginnings are shared by chance.
MIN_PREFIX = 4


def comparable(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.casefold())


def stem(text: str) -> str:
    """Drop a plural ending, so that Customers matches customer_name and Kunden matches Kundenname."""
    word = comparable(text)
    return word[:-1] if len(word) > MIN_PREFIX and word[-1] in "sn" else word


def columns_of(table: dict, names: list[str]) -> list[dict]:
    return [column for column in table["columns"] if column["name"] in names]


def foreign_columns(table: dict) -> set[str]:
    return {name for key in table["foreignKeys"] for name in key["columns"]}


def labels(columns: list[dict]) -> str:
    return ", ".join(dict.fromkeys(column["label"] or column["name"] for column in columns))


def title(table: dict) -> str:
    return table["label"] or table["name"]


def finding(test: str, table: dict, names: list[str], observation: str, situation: str, *, origin: str = "structure", status: str = "suspected") -> dict:
    columns = columns_of(table, names)
    ordered = [column["name"] for column in columns]
    return {"id": f"{test}:{table['name']}:{','.join(ordered)}", "test": test, "origin": origin, "status": status,
            "table": table["name"], "columns": ordered,
            "elementIds": list(dict.fromkeys([table["elementId"], *(column["elementId"] for column in columns)])),
            "observation": observation, "situation": situation, "evidence": None}


def check_key(table: dict) -> list[dict]:
    key = columns_of(table, table["primaryKey"])
    foreign = foreign_columns(table)
    # Values of a multivalued attribute are nothing but their key, and a technical key only numbers the rows.
    if not key or table["role"] == "multivaluedAttribute" or any(column["technical"] and column["name"] not in foreign for column in key):
        return []
    own = [column for column in key if column["name"] not in foreign]
    names = [column["name"] for column in key]
    if own:
        if any(column["type"] == "integer" or IDENTIFIER.search(column["label"]) for column in own):
            return []
        # The same partners at the same moment or on the same day are rarely two different things.
        if len(own) < len(key) and any(column["type"] in ("date", "datetime") for column in own):
            return []
        return [finding("store_two_things", table, names, f"Entries of {title(table)} are told apart only by {labels(key)}.",
                        f"Two different entries of {title(table)} have the same {labels(key)}.")]
    links = [link for link in table["foreignKeys"] if set(link["columns"]) <= set(names)]
    if len(links) < 2 or len(names) == len(table["columns"]):
        return []
    partners = " and ".join(dict.fromkeys(link["references"]["table"] for link in links))
    return [finding("store_two_things", table, names, f"{title(table)} holds each combination of {partners} once.",
                    f"The same {partners} belong together a second time in {title(table)}, with other details.")]


def check_several_values(table: dict) -> list[dict]:
    return [finding("split_field", table, [column["name"]], f"The name of {labels([column])} suggests several values in one field.",
                    f"Some entries of {title(table)} have several values for {labels([column])}, others only one.")
            for column in table["columns"] if column["type"] in TEXT and column["name"] not in foreign_columns(table) and SEVERAL.search(column["label"])]


def numbered_groups(table: dict) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for column in table["columns"]:
        if match := NUMBERED.fullmatch(column["label"].strip()):
            groups.setdefault(comparable(match[1]), []).append(column)
    return {name: columns for name, columns in groups.items() if len(columns) > 1}


def check_numbered(table: dict) -> list[dict]:
    result = []
    for columns in numbered_groups(table).values():
        thing = NUMBERED.fullmatch(columns[0]["label"].strip())[1].strip(" _.-")
        result.append(finding("add_value", table, [column["name"] for column in columns], f"{title(table)} has room for {len(columns)} values of {thing}.",
                              f"One entry of {title(table)} has more than {len(columns)} values of {thing}, others have fewer."))
    return result


def common_start(first: str, second: str) -> int:
    length = 0
    while length < min(len(first), len(second)) and first[length] == second[length]:
        length += 1
    return length


def embedded_things(table: dict, tables: list[dict]) -> list[tuple[list[dict], bool]]:
    """Columns that seem to describe something else, and whether that thing has a table of its own."""
    foreign, key, own = foreign_columns(table), set(table["primaryKey"]), stem(title(table))
    numbered = {column["name"] for columns in numbered_groups(table).values() for column in columns}
    # A key of one column identifies the entry itself; part of a longer key may identify something else.
    free = [column for column in table["columns"] if not column["technical"] and column["name"] not in numbered
            and (len(key) > 1 or column["name"] not in key)]
    result, used = [], set()

    def add(columns: list[dict], has_table: bool) -> None:
        dependents = [column for column in columns if column["name"] not in foreign | key]
        # Dates and amounts with similar names, such as a start and an end, describe the entry itself.
        if any(column["type"] in TEXT for column in dependents) and not key <= {column["name"] for column in columns}:
            result.append((columns, has_table))
            used.update(column["name"] for column in columns)

    for other in sorted(tables, key=lambda other: -len(stem(title(other)))):
        word = stem(title(other))
        if other is table or len(word) < MIN_PREFIX:
            continue
        links = {name for link in table["foreignKeys"] if link["references"]["table"] == other["name"] for name in link["columns"]}
        named = [column for column in free if column["name"] not in used and column["name"] not in foreign and comparable(column["label"]).startswith(word)
                 and not (len(own) >= len(word) and comparable(column["label"]).startswith(own))]
        if named:
            add([column for column in table["columns"] if column in named or column["name"] in links], True)

    rest = sorted((column for column in free if column["name"] not in used), key=lambda column: comparable(column["label"]))
    while rest:
        first, group = comparable(rest[0]["label"]), [rest[0]]
        shared = 0
        for column in rest[1:]:
            length = common_start(first, comparable(column["label"]))
            if length < MIN_PREFIX:
                break
            shared = min(shared or length, length)
            group.append(column)
        rest = rest[len(group):]
        prefix = first[:shared]
        if len(group) > 1 and not prefix.startswith(own) and not (own.startswith(prefix) and len(own) - len(prefix) <= 2):
            add([column for column in table["columns"] if column in group], False)
    return result


def check_embedded(table: dict, tables: list[dict]) -> list[dict]:
    result = []
    for columns, has_table in embedded_things(table, tables):
        names, entry, details = [column["name"] for column in columns], title(table), labels(columns)
        result.append(finding("change_fact", table, names, f"{details} may repeat in several entries of {entry}.",
                              f"The same {details} occur together in several entries of {entry}."))
        if has_table:
            continue
        result += [
            finding("store_alone", table, names, f"{details} can only be stored together with an entry of {entry}.",
                    f"{details} are known, but no entry of {entry} exists for them yet."),
            finding("delete_one", table, names, f"{details} may disappear with the last entry of {entry}.",
                    f"Some {details} occur in only one entry of {entry}, others in several.")]
    return result


def check_required_partner(table: dict, tables: list[dict]) -> list[dict]:
    if table["role"] not in ("entity", "weakEntity"):
        return []
    result, key = [], set(table["primaryKey"])
    for link in table["foreignKeys"]:
        columns = columns_of(table, link["columns"])
        if key & set(link["columns"]) or any(column["nullable"] for column in columns) or link["columns"] in table["uniques"]:
            continue
        partner = title(next(other for other in tables if other["name"] == link["references"]["table"]))
        result.append(finding("store_alone", table, link["columns"], f"An entry of {title(table)} needs {partner}.",
                              f"There is an entry of {title(table)} to which no {partner} belongs yet."))
    return result


def check_structure(tables: list[dict]) -> list[dict]:
    result = []
    for table in tables:
        result += [*check_key(table), *check_several_values(table), *check_numbered(table), *check_embedded(table, tables), *check_required_partner(table, tables)]
    return in_order(result)


def in_order(findings: list[dict]) -> list[dict]:
    return sorted(findings, key=lambda item: TESTS.index(item["test"]))
