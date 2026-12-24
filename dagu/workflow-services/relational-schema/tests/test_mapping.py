import json
from pathlib import Path
import sys
import unittest

SERVICES = Path(__file__).resolve().parents[2]
VERSIONS = SERVICES.parents[1] / "api/src/modeling_api/db/migrations/versions"
sys.path[:0] = [str(SERVICES / "relational-schema/src"), str(SERVICES / "graph-parser/src")]

from dialects import DIALECTS, render
from labels import opposite_bounds, uml_attribute
from mapping import ROLES, map_graph
from review import apply_review
from parser import parse_model

LANGUAGES = {"erm": "v01_connection_rule_aliases/erm_v2.json", "serm": "v01_connection_rule_aliases/serm_v2.json",
             "uml": "v00_initial_data/uml_class_diagram.json"}


def load(path):
    return json.loads((VERSIONS / path).read_text(encoding="utf-8"))


def language(name):
    value = load(LANGUAGES[name])
    return value.get("data", value)


def graph_of(xml, name):
    return parse_model({"source": {"key": "submission"}, "model": {"xml": xml},
                        "languages": [{"languageId": name, "versionId": "1", "data": language(name)}]})["graph"]


def diagram(name, elements, connections=()):
    """elements: (id, type, label[, parent[, fontStyle]]); connections: (id, type, source, target[, label])."""
    from xml.sax.saxutils import quoteattr
    cells = []
    for identity, kind, label, *rest in elements:
        parent, font = (*rest, None, None)[:2]
        style = f'<Object fontStyle="{font}" as="style"/>' if font else ""
        cells.append(f'<Cell id="{identity}" value={quoteattr(label)} vertex="1" parent="{parent or "m"}" diagramElementType="{kind}">{style}</Cell>')
    for identity, kind, source, target, *label in connections:
        cells.append(f'<Cell id="{identity}" value={quoteattr(label[0] if label else "")} edge="1" parent="m" '
                     f'source="{source}" target="{target}" connectionId="{kind}"/>')
    return graph_of(f'<GraphDataModel><root><Cell id="canvas"/><Cell id="m" parent="canvas"/>{"".join(cells)}<Cell id="feedback" parent="canvas"/></root></GraphDataModel>', name)


def erm_shop():
    """Customer 1:N Order N:M Product, weak Position, multivalued phone, subtype, and one unreadable relationship."""
    elements = [("1", "erm-entity", "Customer"), ("2", "erm-key-attribute", "name"), ("3", "erm-attribute", "city"),
                ("4", "erm-multivalued-attribute", "phone"), ("5", "erm-entity", "Order"), ("6", "erm-key-attribute", "orderNo"),
                ("7", "erm-relationship", "places"), ("8", "erm-entity", "Product"), ("9", "erm-relationship", "contains"),
                ("10", "erm-attribute", "quantity"), ("11", "erm-weak-entity", "Reminder"), ("12", "erm-key-attribute", "level"),
                ("13", "erm-weak-relationship", "has"), ("14", "erm-entity", "Business Customer"), ("15", "erm-attribute", "taxId"),
                ("16", "erm-isa", "is_a"), ("17", "erm-relationship", "likes"), ("18", "erm-attribute", "placedOn")]
    links = [("2", "1"), ("3", "1"), ("4", "1"), ("6", "5"), ("10", "9"), ("12", "11"), ("15", "14"), ("18", "7")]
    connections = [(f"a{number}", "erm-attribute-link", *link) for number, link in enumerate(links)]
    connections += [("r1", "erm-association", "1", "7", "1"), ("r2", "erm-association", "7", "5", "mc"),
                    ("r3", "erm-association", "5", "9", "mc"), ("r4", "erm-association", "9", "8", "m"),
                    ("r5", "erm-association", "5", "13", "1"), ("r6", "erm-association", "13", "11", "mc"),
                    ("r7", "erm-association", "1", "17", ""), ("r8", "erm-association", "17", "8", "mc"),
                    ("g1", "erm-generalization", "14", "16"), ("g2", "erm-generalization", "16", "1")]
    return diagram("erm", elements, connections)


def uml_shop():
    return diagram("uml", [
        ("1", "uml-class", "Customer"), ("2", "uml-text-label", "+ customerNo: int {id}\n+ tags: String[*]", "1"),
        ("3", "uml-text-label", "+ move(city: String): void", "1"), ("4", "uml-abstract-class", "<<abstract>>\nOrder"),
        ("5", "uml-text-label", "total: decimal = 0", "4"), ("6", "uml-class", "Express Order"), ("7", "uml-interface", "Sellable"),
    ], [("a", "uml-association", "1", "4", "1 - 0..*"), ("i", "uml-inheritance", "6", "4"), ("z", "uml-realization", "4", "7")])


EXAMPLES = {"erm": erm_shop, "uml": uml_shop,
            "serm": lambda: graph_of(load("v18_game_development/sample_solution.json")["model"]["version"]["data"]["xml"], "serm")}


class MappingTests(unittest.TestCase):
    def tables(self, graph):
        self.schema = map_graph(graph)
        self.codes = {(item["elementId"], item["code"]) for item in self.schema["notTransferred"]}
        self.notes = {(identity, item["code"]) for item in self.schema["notes"] for identity in item["elementIds"]}
        return {table["name"]: table for table in self.schema["tables"]}

    def keys(self, table):
        return [(key["columns"], key["references"]["table"], key["references"]["columns"]) for key in table["foreignKeys"]]

    def column(self, table, name):
        return next(column for column in table["columns"] if column["name"] == name)

    def test_erm_rules(self):
        tables = self.tables(erm_shop())
        self.assertEqual(self.keys(tables["order"]), [(["customer_name"], "customer", ["name"])])
        self.assertFalse(self.column(tables["order"], "customer_name")["nullable"])
        self.assertEqual(self.column(tables["order"], "placed_on")["elementId"], "18")
        self.assertEqual(tables["contains"]["primaryKey"], ["product_row_id", "order_no"])
        self.assertEqual(tables["reminder"]["primaryKey"], ["level", "order_no"])
        self.assertEqual(tables["customer_phone"]["primaryKey"], ["customer_name", "phone"])
        self.assertEqual(self.keys(tables["business_customer"]), [(["customer_name"], "customer", ["name"])])
        self.assertEqual(tables["business_customer"]["primaryKey"], ["customer_name"])
        self.assertTrue(self.column(tables["product"], "row_id")["technical"])
        self.assertIn(("8", "KEY_MISSING"), self.notes)
        self.assertIn(("17", "CARDINALITY_MISSING"), self.codes)
        self.assertNotIn("likes", tables)

    def test_serm_reuses_drawn_foreign_keys(self):
        tables = self.tables(EXAMPLES["serm"]())
        self.assertEqual(len(tables), 14)
        self.assertEqual([column["name"] for column in tables["fortsetzung"]["columns"]], ["vorgänger", "nachfolger"])
        self.assertEqual(len(tables["arbeitseinsatz"]["primaryKey"]), 5)
        self.assertIn((["versions_nr", "plattform_nr", "videospiel_nr"], "spieleversion", ["versions_nr", "plattform_nr", "videospiel_nr"]),
                      self.keys(tables["arbeitseinsatz"]))
        self.assertEqual(tables["reihen_zuordnung"]["uniques"], [["videospiel_nr"]])
        self.assertEqual(self.schema["notTransferred"], [])

    def test_serm_adds_missing_foreign_keys(self):
        tables = self.tables(diagram("serm", [
            ("1", "serm-entity", "A"), ("2", "serm-attribute", "aNr", "1", 4), ("3", "serm-entity", "B"),
            ("4", "serm-attribute", "bNr", "3", 4), ("5", "serm-relationship", "AB")],
            [("x", "serm-0-n", "1", "5"), ("y", "serm-0-n", "3", "5")]))
        self.assertEqual(tables["ab"]["primaryKey"], ["a_nr", "b_nr"])

    def test_uml_attributes_types_and_operations(self):
        tables = self.tables(uml_shop())
        self.assertEqual(self.column(tables["customer"], "customer_no")["type"], "integer")
        self.assertEqual(self.column(tables["order"], "customer_no")["type"], "integer")
        self.assertEqual(self.column(tables["order"], "total")["type"], "decimal")
        self.assertIn("customer_tags", tables)
        self.assertEqual(self.column(tables["express_order"], "order_row_id")["elementId"], "i")
        self.assertTrue({("3", "OPERATION"), ("7", "NO_RELATIONAL_COUNTERPART"), ("z", "NO_RELATIONAL_COUNTERPART")} <= self.codes)

    def test_circular_and_recursive_models(self):
        tables = self.tables(diagram("erm", [
            ("1", "erm-weak-entity", "A"), ("2", "erm-weak-entity", "B"), ("3", "erm-weak-relationship", "r"),
            ("4", "erm-weak-relationship", "s"), ("5", "erm-relationship", "knows")], [
            ("a", "erm-association", "1", "3", "1"), ("b", "erm-association", "3", "2", "mc"),
            ("c", "erm-association", "2", "4", "1"), ("d", "erm-association", "4", "1", "mc"),
            ("e", "erm-association", "1", "5", "mc"), ("f", "erm-association", "5", "1", "mc")]))
        self.assertIn("CIRCULAR_KEY", {code for _identity, code in self.codes})
        self.assertEqual(len(self.keys(tables["knows"])), 2)
        for dialect in DIALECTS:
            render(self.schema, dialect)

    def test_nothing_is_lost_and_results_are_stable(self):
        for name, example in EXAMPLES.items():
            with self.subTest(name):
                graph = example()
                schema = map_graph(graph)
                nodes = {node["id"]: node for node in graph["nodes"]}
                columns = [column for table in schema["tables"] for column in table["columns"]]
                self.assertTrue(all(item["elementId"] in nodes for item in schema["tables"] + columns))
                traced = {item["elementId"] for item in schema["tables"] + columns + schema["notTransferred"]}
                lost = [identity for identity, node in nodes.items() if identity not in traced and node["kind"] == "modelElement"
                        and ROLES["elements"].get(node["type"], {}).get("role") not in ("relationship", "identifyingRelationship", "generalization")]
                self.assertEqual(lost, [])
                graph["nodes"].reverse()
                graph["edges"].reverse()
                self.assertEqual(map_graph(graph), schema)

    def review(self, schema):
        return [{"name": table["name"], "newName": table["name"], "columns": [
            {"name": column["name"], "newName": column["name"], "type": column["type"],
             **{name: column.get(name) for name in ("length", "precision", "scale")},
             "nullable": column["nullable"], "key": column["name"] in table["primaryKey"]} for column in table["columns"]]}
            for table in schema["tables"]]

    def test_review_keeps_references_consistent(self):
        schema = map_graph(erm_shop())
        unchanged = apply_review(schema["tables"], self.review(schema))
        self.assertEqual([render({"tables": unchanged}, dialect) for dialect in DIALECTS], [render(schema, dialect) for dialect in DIALECTS])

        review = self.review(schema)
        edits = {(table["name"], column["name"]): column for table in review for column in table["columns"]}
        next(table for table in review if table["name"] == "customer")["newName"] = "client"
        edits["customer", "name"].update(newName="client_no", type="integer")
        edits["customer", "city"].update(type="varchar", length=80, key=True)
        edits["product", "row_id"]["newName"] = "product_id"
        tables = {table["name"]: table for table in apply_review(schema["tables"], review)}
        self.assertEqual(tables["client"]["primaryKey"], ["client_no", "city"])
        # Other tables still refer to the former key, so it stays unique, and they follow its name and type.
        self.assertIn(["client_no"], tables["client"]["uniques"])
        for table in tables.values():
            for key in table["foreignKeys"]:
                self.assertIn(key["references"]["table"], tables)
                if key["references"]["table"] == "client":
                    self.assertEqual(key["references"]["columns"], ["client_no"])
                    self.assertEqual({self.column(table, name)["type"] for name in key["columns"]}, {"integer"})
        for dialect in DIALECTS:
            self.assertIn("VARCHAR(80)", "".join(render({"tables": list(tables.values())}, dialect)))

    def test_review_rejects_invalid_changes(self):
        schema = map_graph(erm_shop())
        for change in ({"newName": "city"}, {"newName": "a; drop table b"}, {"newName": ""}, {"type": "xml"}, {"key": False},
                       {"type": "varchar", "length": 0}, {"type": "char", "length": 256}, {"type": "text"}, {"type": "decimal", "precision": 5, "scale": 6}):
            review = self.review(schema)
            next(column for table in review if table["name"] == "customer" for column in table["columns"] if column["name"] == "name").update(change)
            with self.subTest(change), self.assertRaises(ValueError):
                apply_review(schema["tables"], review)
        with self.assertRaises(ValueError):
            apply_review(schema["tables"], self.review(schema)[1:])

    def test_dialects_settle_key_types(self):
        schema = map_graph(EXAMPLES["serm"]())
        self.assertIn("videospiel_nr VARCHAR(255) NOT NULL", "\n".join(render(schema, "postgresql")))
        # Five key columns share the 3072 bytes of an InnoDB index.
        self.assertIn("videospiel_nr VARCHAR(153)", "\n".join(render(schema, "mysql")))

    def test_every_configured_type_exists(self):
        known = {kind: set() for kind in ROLES}
        for file in [*LANGUAGES.values(), "v00_initial_data/erm.json", "v00_initial_data/serm.json"]:
            data = load(file)
            for kind in ROLES:
                known[kind].update(item["type"] for item in data.get("data", data)[kind])
        for kind, roles in ROLES.items():
            self.assertEqual(set(roles) - known[kind], set())


class LabelTests(unittest.TestCase):
    def test_cardinality_notations(self):
        def upper(*texts):
            bounds = opposite_bounds(*texts)
            return bounds and [(bound["lower"], bound["upper"]) for bound in bounds]
        self.assertEqual(upper("1", "mc"), [(1, 1), (0, "n")])
        self.assertEqual(upper("1", "N"), [(None, 1), (None, "n")])
        self.assertEqual(upper("(0,n)", "(1,1)"), [(1, 1), (0, "n")])
        self.assertEqual(upper("0..1", "1..*"), [(0, 1), (1, "n")])
        self.assertIsNone(upper("(0,n)", "1"))
        self.assertIsNone(upper("", "n"))

    def test_uml_lines(self):
        self.assertEqual(uml_attribute("- /name : String = getName()")["label"], "name")
        self.assertEqual(uml_attribute("preis (EUR): decimal")["type"], "decimal")
        for line, expected in (("name: String", ("varchar", {"length": 255})), ("name: varchar(80)", ("varchar", {"length": 80})),
                               ("plz: char(5)", ("char", {"length": 5})), ("preis: decimal(8,3)", ("decimal", {"precision": 8, "scale": 3})),
                               ("seit: timestamp", ("datetime", {}))):
            attribute = uml_attribute(line)
            self.assertEqual((attribute["type"], attribute["details"]), expected)
        self.assertTrue(uml_attribute("phones: String[0..*]")["many"])
        self.assertFalse(uml_attribute("phone: String[0..1]")["many"])
        self.assertIsNone(uml_attribute("+ save()"))
        self.assertEqual(uml_attribute("a: Address")["unknownType"], "Address")


if __name__ == "__main__":
    unittest.main()
