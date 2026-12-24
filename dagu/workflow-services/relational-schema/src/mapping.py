"""Map a graph-result/v1 graph to a neutral relational schema by fixed rules.

The mapping never improves a model. What a diagram does not state is reported, not guessed.
"""
import json
from pathlib import Path
import re

from labels import PAIR, cardinality, comparable, has_format, one_line, opposite_bounds, plain_text, sql_name, type_details, uml_attribute

ROLES = json.loads(Path(__file__).with_name("roles.json").read_text(encoding="utf-8"))
ENTITIES = ("entity", "weakEntity", "associativeEntity")
RELATIONSHIPS = ("relationship", "identifyingRelationship")
ATTRIBUTES = ("attribute", "keyAttribute", "multivaluedAttribute")
TECHNICAL_KEY = "row_id"


def natural(identity: str) -> list:
    """Order cell IDs like 9 < 10. The graph does not carry the drawn order."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part) for part in re.split(r"(\d+)", identity) if part]


class Mapping:
    def __init__(self, graph: dict):
        self.nodes = {node["id"]: node for node in sorted(graph["nodes"], key=lambda node: natural(node["id"]))}
        self.roles = {identity: ROLES["connections" if node["kind"] == "connection" else "elements"].get(node["type"], {})
                      for identity, node in self.nodes.items()}
        self.parents, self.children, self.ends = {}, {}, {}
        for edge in graph["edges"]:
            if edge["kind"] == "contains":
                self.parents[edge["source"]] = edge["target"]
                self.children.setdefault(edge["target"], []).append(edge["source"])
            elif edge["role"] == "source":
                self.ends.setdefault(edge["target"], {})["source"] = edge["source"]
            else:
                self.ends.setdefault(edge["source"], {})["target"] = edge["target"]
        for identities in self.children.values():
            identities.sort(key=natural)
        self.links = {}
        for identity in self.nodes:
            source, target = self.connected(identity)
            if self.role(identity) and source and target:
                self.links.setdefault(source, []).append((identity, target))
                if target != source:
                    self.links.setdefault(target, []).append((identity, source))
        self.tables, self.by_element, self.multivalued = [], {}, []
        self.used, self.missing, self.notes = set(), [], []

    def role(self, identity: str) -> str | None:
        return self.roles[identity].get("role")

    def connected(self, connection: str) -> tuple[str | None, str | None]:
        ends = self.ends.get(connection, {})
        return ends.get("source"), ends.get("target")

    def label(self, identity: str) -> str:
        return one_line(self.nodes[identity]["label"])

    def note(self, code: str, identities: list[str], message: str) -> None:
        self.notes.append({"code": code, "elementIds": sorted(set(identities), key=natural), "message": message})

    def skip(self, identity: str, code: str, reason: str, label: str | None = None) -> None:
        self.missing.append({"elementId": identity, "type": self.nodes[identity]["type"],
                             "label": self.label(identity) if label is None else label, "code": code, "reason": reason})

    # Tables and columns

    def free_name(self, text: str, fallback: str, taken: set[str], identity: str) -> str:
        base = sql_name(text)
        if not base:
            self.note("UNNAMED_ELEMENT", [identity], f"The element has no usable name and is called {fallback}.")
            base = fallback
        name, number = base, 2
        while name in taken:
            name, number = f"{base}_{number}", number + 1
        return name

    def add_table(self, identity: str, label: str, role: str) -> dict:
        name = self.free_name(label, "table", {table["name"] for table in self.tables}, identity)
        table = {"name": name, "label": label, "role": role, "elementId": identity, "columns": [],
                 "primaryKey": [], "foreignKeys": [], "uniques": []}
        if sql_name(label) and name != sql_name(label):
            self.note("DUPLICATE_NAME", [identity], f"Another table has the same name; this one is called {name}.")
        self.tables.append(table)
        self.used.add(identity)
        return table

    def add_column(self, table: dict, identity: str, label: str, *, type: str = "varchar", details: dict | None = None, nullable: bool = True,
                   technical: bool = False, foreign: bool = False, typed: bool = False, name: str | None = None) -> dict:
        taken = {column["name"] for column in table["columns"]}
        wanted = name or label
        column = {"name": self.free_name(wanted, "column", taken, identity), "label": label, "type": type, **(details or type_details(type)),
                  "typeSource": "technical" if technical else "diagram" if typed else "open",
                  "nullable": nullable, "technical": technical, "elementId": identity,
                  "_foreign": foreign, "_references": set()}
        if sql_name(wanted) and column["name"] != sql_name(wanted):
            self.note("DUPLICATE_NAME", [identity], f"{table['name']} already has this column; this one is called {column['name']}.")
        table["columns"].append(column)
        self.used.add(identity)
        return column

    def columns(self, table: dict, names: list[str]) -> list[dict]:
        return [next(column for column in table["columns"] if column["name"] == name) for name in names]

    def set_key(self, table: dict, columns: list[dict]) -> None:
        for column in columns:
            column["nullable"] = False
            if column["name"] not in table["primaryKey"]:
                table["primaryKey"].append(column["name"])

    def reference(self, table: dict, links: list[dict]) -> None:
        """Add foreign keys. Columns that the model already marks as foreign are reused, not doubled."""
        marked = [column for column in table["columns"] if column["_foreign"]]
        for link in links:
            target = link["table"]
            link["columns"] = {}
            for key in self.columns(target, target["primaryKey"]):
                names = {comparable(key["label"]), comparable(f"{target['label']} {key['label']}")}
                match = next((column for column in marked if comparable(column["label"]) in names
                              and target["name"] not in column["_references"]), None)
                if match:
                    match["_references"].add(target["name"])
                    link["columns"][key["name"]] = match
        # A foreign key may carry another name (predecessor, successor); accept it only if nothing else fits.
        free = [column for column in marked if not column["_references"]]
        pending = [(link, key) for link in links for key in link["table"]["primaryKey"] if key not in link["columns"]]
        if free and pending:
            targets = {link["table"]["name"] for link, _key in pending}
            single = all(len(link["table"]["primaryKey"]) == 1 for link, _key in pending)
            if len(free) == len(pending) and len(targets) == 1 and (single or len(pending) == 1):
                for column, (link, key) in zip(free, pending):
                    column["_references"].add(link["table"]["name"])
                    link["columns"][key] = column
            else:
                unclear = {link["elementId"]: link for link, _key in pending}
                for identity, link in unclear.items():
                    self.skip(identity, "FOREIGN_KEY_UNCLEAR",
                              f"It is unclear which columns of {table['name']} refer to {link['table']['name']}.")
                    for column in link["columns"].values():
                        column["_references"].discard(link["table"]["name"])
                links = [link for link in links if link["elementId"] not in unclear]
        for link in links:
            target = link["table"]
            twins = [other for other in links if other["table"] is target]
            if marked and len({other["unique"] for other in twins}) > 1:
                if link is twins[0]:
                    self.note("UNIQUENESS_UNCLEAR", [other["elementId"] for other in twins],
                              f"Several connections lead to {target['name']}; the diagram does not state which column each one uses.")
                unique = False
            else:
                unique = link["unique"]
            names = []
            for key in self.columns(target, target["primaryKey"]):
                column = link["columns"].get(key["name"])
                if column is None:
                    unmarked = [other for other in table["columns"] if marked and not other["_foreign"]
                                and comparable(other["label"]) == comparable(key["label"])]
                    prefix = link.get("role") or target["label"]
                    repeated = comparable(key["name"]).startswith(comparable(prefix))
                    column = self.add_column(
                        table, link["elementId"], f"{prefix} {key['label']}".strip(), type=key["type"],
                        details={name: key[name] for name in ("length", "precision", "scale") if name in key},
                        technical=key["technical"],
                        name=key["name"] if repeated else f"{sql_name(prefix)}_{key['name']}")
                    if unmarked:
                        self.note("FOREIGN_KEY_NOT_MARKED", [unmarked[0]["elementId"], link["elementId"]],
                                  f"{unmarked[0]['name']} is not marked as a foreign key, so {column['name']} was added.")
                column["nullable"] = link["nullable"] and column["nullable"]
                names.append(column["name"])
            table["foreignKeys"].append({"columns": names, "elementId": link["elementId"],
                                         "references": {"table": target["name"], "columns": list(target["primaryKey"])}})
            if unique:
                table["uniques"].append(names)
            if link.get("key"):
                self.set_key(table, self.columns(table, names))
            self.used.add(link["elementId"])

    # Attributes

    def attributes(self, owner: str) -> list[dict]:
        found = []

        def contained(identity: str) -> None:
            for child in self.children.get(identity, []):
                if self.role(child) in ATTRIBUTES:
                    found.append(child)
                elif self.nodes[child]["kind"] == "structuralElement":
                    contained(child)

        contained(owner)
        linked = [(connection, other) for connection, other in self.links.get(owner, []) if self.role(other) in ATTRIBUTES]
        self.used.update(connection for connection, _other in linked)
        found += [other for _connection, other in linked]
        return [attribute for identity in dict.fromkeys(found) for attribute in self.read_attribute(identity, {owner})]

    def read_attribute(self, identity: str, path: set[str]) -> list[dict]:
        node, config = self.nodes[identity], self.roles[identity]
        self.used.add(identity)
        parts = [(connection, other) for connection, other in self.links.get(identity, [])
                 if self.role(other) in ATTRIBUTES and other not in path
                 and not any(self.role(owner) not in ATTRIBUTES for _link, owner in self.links.get(other, []))]
        key = config["role"] == "keyAttribute" or has_format(node, config.get("keyFormatting"))
        many = config["role"] == "multivaluedAttribute"
        if parts:
            self.used.update(connection for connection, _other in parts)
            leaves = [leaf for _connection, other in parts for leaf in self.read_attribute(other, path | {identity})]
            self.note("COMPOSITE_ATTRIBUTE", [identity], "Only the parts of a composite attribute become columns.")
            if many:
                return [{"id": identity, "label": self.label(identity), "key": False, "foreign": False, "many": True, "parts": leaves}]
            return [{**leaf, "key": leaf["key"] or key} for leaf in leaves]
        if config.get("textSyntax") == "uml":
            return self.read_uml(identity)
        return [{"id": identity, "label": self.label(identity), "type": "varchar", "key": key and not many, "many": many,
                 "foreign": has_format(node, config.get("foreignKeyFormatting"))}]

    def read_uml(self, identity: str) -> list[dict]:
        result = []
        for line in plain_text(self.nodes[identity]["label"]).splitlines():
            if not re.search(r"\w", line):
                continue
            attribute = uml_attribute(line)
            if attribute is None:
                self.skip(identity, "OPERATION", "Operations have no counterpart in a relational schema.", line.strip())
                continue
            unknown = attribute.pop("unknownType")
            if unknown:
                self.note("UNKNOWN_TYPE", [identity], f"The type {unknown} is unknown; please check the type of the column.")
            result.append({"id": identity, **attribute})
        return result

    def add_attributes(self, table: dict, attributes: list[dict], *, keys: bool = True) -> list[dict]:
        """Create the columns and return those that the model marks as key."""
        marked = []
        for attribute in attributes:
            if attribute["many"]:
                self.multivalued.append((table, attribute))
                continue
            column = self.add_column(table, attribute["id"], attribute["label"], type=attribute["type"], details=attribute.get("details"),
                                     typed=attribute.get("typed", False), foreign=attribute["foreign"])
            if attribute["key"] and keys:
                marked.append(column)
            elif attribute["key"]:
                self.note("KEY_NOT_USED", [attribute["id"]], f"{column['name']} belongs to a relationship without a table of its own and is no key there.")
        return marked

    def add_multivalued(self) -> None:
        for owner, attribute in self.multivalued:
            table = self.add_table(attribute["id"], f"{owner['label']} {attribute['label']}".strip(), "multivaluedAttribute")
            self.reference(table, [{"table": owner, "elementId": attribute["id"], "nullable": False, "unique": False, "key": True}])
            values = attribute.get("parts") or [{**attribute, "many": False}]
            for value in values:
                if value["many"]:
                    self.skip(value["id"], "NESTED_MULTIVALUED_ATTRIBUTE", "A multivalued part of a multivalued attribute is not supported.")
                    continue
                self.set_key(table, [self.add_column(table, value["id"], value["label"], type=value["type"], details=value.get("details"), typed=value.get("typed", False))])

    # Relationships

    def end_text(self, connection: str, kind: str) -> str:
        texts = [self.label(child) for child in self.children.get(connection, [])
                 if self.nodes[child].get("connectionLabelId") == kind]
        return next((text for text in texts if text), "")

    def participants(self, node: str) -> list[dict]:
        return [{"element": other, "connection": connection, "role": self.end_text(connection, "role"),
                 "text": self.end_text(connection, "cardinality") or self.label(connection)}
                for connection, other in self.links.get(node, []) if self.role(other) in ENTITIES]

    def bounds(self, ends: list[dict]) -> tuple[dict, dict] | None:
        return opposite_bounds(ends[0]["text"], ends[1]["text"]) if len(ends) == 2 else None

    def limits(self, identity: str, bounds: list[dict]) -> None:
        """Foreign keys express neither a minimum of partners nor a maximum above one."""
        if any((bound["lower"] or 0) > 1 or (bound["upper"] != 1 and bound["lower"] == 1) or bound["upper"] not in (1, "n") for bound in bounds):
            self.note("MULTIPLICITY_NOT_ENFORCED", [identity], "The database does not enforce the minimum or maximum number of partners.")

    def collect_generalizations(self) -> list[tuple[str, str, str]]:
        """(subtype, supertype, element) triples."""
        found = []
        for identity in self.nodes:
            if self.role(identity) != "generalization":
                continue
            if self.nodes[identity]["kind"] == "connection":
                subtype, supertype = self.connected(identity)
                if subtype and supertype and self.role(subtype) in ENTITIES and self.role(supertype) in ENTITIES:
                    found.append((subtype, supertype, identity))
                continue
            sides = {"source": [], "target": []}
            for connection, other in self.links.get(identity, []):
                if self.role(other) in ENTITIES:
                    sides["target" if self.connected(connection)[0] == identity else "source"].append((connection, other))
            supertypes = sides.pop(self.roles[identity]["supertypeEnd"])
            subtypes = next(iter(sides.values()))
            if len(supertypes) != 1 or not subtypes:
                self.skip(identity, "GENERALIZATION_UNCLEAR", "The diagram does not state exactly one supertype and at least one subtype.")
                continue
            self.used.update([identity, *(connection for connection, _other in supertypes + subtypes)])
            found += [(subtype, supertypes[0][1], identity) for _connection, subtype in subtypes]
            self.note("GENERALIZATION_NOT_ENFORCED", [identity], "The database does not enforce whether subtypes exclude each other or are complete.")
        return found

    def collect_relationships(self) -> list[dict]:
        found = []
        for identity in self.nodes:
            role, is_connection = self.role(identity), self.nodes[identity]["kind"] == "connection"
            if role not in RELATIONSHIPS:
                continue
            if not is_connection:
                ends = self.participants(identity)
                if len(ends) < 2:
                    self.skip(identity, "RELATIONSHIP_INCOMPLETE", "The relationship connects fewer than two entities.")
                    continue
                found.append({"id": identity, "identifying": role == "identifyingRelationship", "ends": ends, "label": self.label(identity)})
                continue
            source, target = self.connected(identity)
            if not source or not target or self.role(source) not in ENTITIES or self.role(target) not in ENTITIES:
                continue
            text = self.label(identity)
            pair = PAIR.fullmatch(text)
            found.append({"id": identity, "identifying": False, "label": "" if pair or cardinality(text) else text, "ends": [
                {"element": element, "connection": identity, "role": "", "text": pair[index] if pair else ""}
                for index, element in ((1, source), (2, target))]})
        return found

    def split_identifying(self, relationships: list[dict]) -> dict[str, list[dict]]:
        """Owner links per weak entity; relationships that identify something are marked as done."""
        owners = {}
        for relationship in relationships:
            ends = relationship["ends"]
            weak = [end for end in ends if self.role(end["element"]) == "weakEntity"]
            if not relationship["identifying"] or not weak:
                continue
            bounds = self.bounds(ends)
            if len(weak) > 1:
                # Two weak entities: only the cardinality tells which one depends on the other.
                weak = [end for end, own, other in zip(ends, bounds, reversed(bounds)) if own["upper"] != 1 and other["upper"] == 1] if bounds else []
            relationship["done"] = True
            if len(weak) != 1:
                self.skip(relationship["id"], "OWNER_UNCLEAR", "The diagram does not state which entity depends on the other one.")
                continue
            if bounds and bounds[1 - ends.index(weak[0])]["upper"] != 1:
                self.note("CARDINALITY_CONTRADICTION", [relationship["id"]], "A weak entity has one owner here, although the cardinality allows several.")
            relationship["holder"] = weak[0]["element"]
            owners.setdefault(weak[0]["element"], []).extend(
                {"target": end["element"], "elementId": relationship["id"], "role": end["role"], "nullable": False, "unique": False, "key": True}
                for end in ends if end is not weak[0])
            self.used.update([relationship["id"], *(end["connection"] for end in ends)])
        return owners

    def map_relationship(self, relationship: dict) -> None:
        identity, ends = relationship["id"], relationship["ends"]
        attributes = self.attributes(identity)
        links = [{"table": self.by_element[end["element"]], "elementId": identity, "role": end["role"],
                  "nullable": False, "unique": False, "key": True} for end in ends]
        if relationship.get("done"):
            if "holder" in relationship:
                self.add_attributes(self.by_element[relationship["holder"]], attributes, keys=False)
            else:
                self.skip_attributes(attributes)
            return
        bounds = self.bounds(ends)
        if len(ends) == 2 and bounds is None:
            self.skip(identity, "CARDINALITY_MISSING", "The diagram does not state a readable cardinality at both ends.")
            self.skip_attributes(attributes)
            return
        self.used.update([identity, *(end["connection"] for end in ends)])
        if len(ends) == 2:
            self.limits(identity, bounds)
        single = [index for index, bound in enumerate(bounds or ()) if bound["upper"] == 1]
        if not single:
            label = relationship["label"] or " ".join(link["table"]["label"] for link in links)
            table = self.add_table(identity, label, "relationship")
            keys = self.add_attributes(table, attributes)
            self.reference(table, links)
            self.set_key(table, keys)
            if len(ends) > 2 and any((cardinality(end["text"]) or {}).get("upper") == 1 for end in ends):
                self.note("MULTIPLICITY_NOT_ENFORCED", [identity], "The key combines all participants; a maximum of one is not enforced.")
            return
        # 1:N stores the reference on the N side. 1:1 prefers the side that needs its partner, else the second one.
        target = single[0]
        if len(single) == 2:
            target = 1 if bounds[1]["lower"] == 1 and bounds[0]["lower"] != 1 else 0
            self.note("ONE_TO_ONE_PLACEMENT", [identity], f"The foreign key of the 1:1 relationship is stored in {links[1 - target]['table']['name']}.")
            if bounds[1 - target]["lower"] == 1:
                self.note("MULTIPLICITY_NOT_ENFORCED", [identity], "The database does not enforce that both sides need a partner.")
        holder = links[1 - target]["table"]
        self.add_attributes(holder, attributes, keys=False)
        self.reference(holder, [{**links[target], "key": False, "nullable": bounds[target]["lower"] != 1, "unique": len(single) == 2}])

    def skip_attributes(self, attributes: list[dict]) -> None:
        for attribute in attributes:
            for part in attribute.get("parts", [attribute]):
                self.skip(part["id"], "OWNER_NOT_TRANSFERRED", "The element that the attribute belongs to was not transferred.")

    # Entities

    def map_entities(self, generalizations: list, owners: dict[str, list[dict]]) -> None:
        entities = [identity for identity in self.nodes if self.role(identity) in ENTITIES]
        keys, identifying, ordinary = {}, {}, {}
        for identity in entities:
            table = self.by_element[identity] = self.add_table(identity, self.label(identity), self.role(identity))
            keys[identity] = self.add_attributes(table, self.attributes(identity))
            identifying[identity], ordinary[identity] = list(owners.get(identity, [])), []
        for subtype, supertype, element in generalizations:
            # A notation that marks foreign keys states the key of a subtype itself.
            explicit = any(column["_foreign"] for column in keys[subtype])
            (ordinary if explicit else identifying)[subtype].append(
                {"target": supertype, "elementId": element, "nullable": False, "unique": True, "key": not explicit, "inherits": True})
        for identity in self.nodes:
            source, target = self.connected(identity)
            if self.role(identity) == "dependency" and source in keys and target in keys:
                config = self.roles[identity]
                key = self.role(target) == "associativeEntity" and not keys[target]
                (identifying if key else ordinary)[target].append(
                    {"target": source, "elementId": identity, "role": self.end_text(identity, "role"), "nullable": False,
                     "unique": config["upper"] == 1, "key": key})
                self.limits(identity, [config])
                if config["upper"] == 1 and config["lower"] == 1:
                    self.note("MULTIPLICITY_NOT_ENFORCED", [identity], "The database does not enforce that both sides need a partner.")
        for identity in entities:
            if self.role(identity) != "associativeEntity" or self.participants(identity) == []:
                continue
            ends = [end for end in self.participants(identity) if self.role(end["connection"]) == "link"]
            bounds = self.bounds(ends)
            single = [index for index, bound in enumerate(bounds or ()) if bound["upper"] == 1]
            if len(ends) == 2 and bounds is None:
                self.note("CARDINALITY_MISSING", [identity], "Without cardinalities, the key combines all participants.")
            for index, end in enumerate(ends):
                key = not keys[identity] and not (len(single) == 1 and index == single[0])
                (identifying if key else ordinary)[identity].append(
                    {"target": end["element"], "elementId": end["connection"], "role": end["role"], "nullable": False,
                     "unique": False, "key": key})

        state = {}

        def build(identity: str) -> bool:
            """Finish the key of an entity after the keys it is built from."""
            if identity in state:
                return state[identity]
            state[identity] = False
            table, links = self.by_element[identity], []
            for link in identifying[identity]:
                if build(link["target"]):
                    links.append({**link, "table": self.by_element[link["target"]]})
                else:
                    self.skip(link["elementId"], "CIRCULAR_KEY", "The keys of these entities depend on each other in a circle.")
            self.reference(table, links)
            if any(link.get("inherits") for link in links) and keys[identity]:
                # A subtype shares the key of its supertype; its own key stays unique.
                names = [column["name"] for column in keys[identity]]
                for column in keys[identity]:
                    column["nullable"] = False
                table["uniques"].append(names)
            else:
                self.set_key(table, keys[identity])
            weak_without_key = self.role(identity) == "weakEntity" and not keys[identity]
            if not table["primaryKey"] or weak_without_key:
                # The key is reported as missing, but rows still have to be told apart.
                column = self.add_column(table, identity, TECHNICAL_KEY, type="integer", technical=True)
                self.set_key(table, [column])
                self.note("KEY_MISSING", [identity], f"The model states no key; {table['name']} got the technical column {column['name']}.")
            if self.role(identity) == "weakEntity" and not owners.get(identity):
                self.note("OWNER_MISSING", [identity], "The weak entity has no identifying relationship to an owner.")
            state[identity] = True
            return True

        for identity in entities:
            build(identity)
        for identity in entities:
            self.reference(self.by_element[identity], [{**link, "table": self.by_element[link["target"]]} for link in ordinary[identity]])
            for column in self.by_element[identity]["columns"]:
                if column["_foreign"] and not column["_references"]:
                    self.note("FOREIGN_KEY_WITHOUT_TARGET", [column["elementId"]], f"{column['name']} is marked as a foreign key, but no connection explains it.")

    # Result

    def leftovers(self) -> None:
        """No element may disappear silently."""
        reported = {item["elementId"] for item in self.missing}
        reasons = {
            "link": ("CONNECTION_WITHOUT_MEANING", "The connection does not link an entity with a relationship, attribute or generalization."),
            "attribute": ("ATTRIBUTE_WITHOUT_OWNER", "The attribute does not belong to an element that became a table."),
        }
        for identity, node in self.nodes.items():
            if identity in self.used or identity in reported or node["kind"] == "structuralElement":
                continue
            if node["kind"] == "connectionLabel":
                parent = self.parents.get(identity)
                if not self.label(identity) or parent in reported or (parent in self.used and node.get("connectionLabelId") in ("role", "cardinality")):
                    continue
            role = self.role(identity)
            if node["kind"] == "connection" and any(end is None or end in reported for end in self.connected(identity)):
                code, reason = "CONNECTION_INCOMPLETE", "An end of the connection is open or was not transferred."
            elif role is None:
                code, reason = "NO_RELATIONAL_COUNTERPART", "This element type has no counterpart in a relational schema."
            else:
                code, reason = reasons.get("attribute" if role in ATTRIBUTES else role, ("CONNECTION_INCOMPLETE", "The connection does not link two entities."))
            self.skip(identity, code, reason)

    def finish_table(self, table: dict) -> dict:
        key = set(table["primaryKey"])
        referencing = {name for link in table["foreignKeys"] for name in link["columns"]}
        for column in table["columns"]:
            if column["name"] in referencing:
                # The type of a foreign key is that of the column it refers to.
                column["typeSource"] = "reference"
        columns = sorted(table["columns"], key=lambda column: (column["name"] not in key, column["name"] in key and not column["technical"]))
        order = [column["name"] for column in columns]
        uniques = []
        for names in table["uniques"]:
            if set(names) != key and names not in uniques:
                uniques.append(names)
        return {**table, "columns": [{name: value for name, value in column.items() if not name.startswith("_")} for column in columns],
                "primaryKey": sorted(key, key=order.index), "uniques": uniques}

    def run(self) -> dict:
        generalizations = self.collect_generalizations()
        relationships = self.collect_relationships()
        self.map_entities(generalizations, self.split_identifying(relationships))
        for relationship in relationships:
            self.map_relationship(relationship)
        self.add_multivalued()
        self.leftovers()
        return {"tables": [self.finish_table(table) for table in self.tables],
                "notTransferred": sorted(self.missing, key=lambda item: natural(item["elementId"])),
                "notes": sorted(self.notes, key=lambda item: (item["code"], [natural(identity) for identity in item["elementIds"]], item["message"]))}


def map_graph(graph: dict) -> dict:
    return Mapping(graph).run()
