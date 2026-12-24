#!/usr/bin/env python3
"""Turn a graph-result/v1 into a neutral relational schema, and that schema, as reviewed by a person, into SQL scripts."""
import argparse
import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import sys

from dialects import DIALECTS, render
from mapping import map_graph
from review import apply_review
import workflow_io
from workflow_io import Workspace, identifier, read_input, workspace, write_output

SERVICE = "relational-schema"
VERSION = "1.2.0"
RESOURCES = ("main.py", "mapping.py", "labels.py", "dialects.py", "review.py", "roles.json")
MAX_INPUT_BYTES = 8 * 1024 * 1024
GRAPH_HASH_FIELDS = ("source", "languageResources", "producer", "graph", "completeness", "diagnostics")


def content_hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def run(payload: dict, store: Workspace | None = None) -> dict:
    """The input decides the step: a graph becomes a neutral schema, a neutral schema becomes SQL."""
    data = payload.get("result")
    if (payload.get("schema") != "workflow-result/v1" or payload.get("schemaVersion") != 1 or payload.get("status") != "ok"
            or not isinstance(data, dict) or data.get("schema") not in ("graph-result/v1", "relational-schema/v1")):
        raise ValueError("a successful workflow-result/v1 with a graph-result/v1 or relational-schema/v1 is required")
    evaluation_id = identifier(data.get("evaluationId"))
    from_graph = data["schema"] == "graph-result/v1"
    if from_graph:
        if data.get("graphHash") != content_hash({field: data[field] for field in GRAPH_HASH_FIELDS}):
            raise ValueError("graph hash does not match the graph-result/v1 content")
    elif data.get("schemaHash") != content_hash({field: value for field, value in data.items() if field != "schemaHash"}):
        raise ValueError("schema hash does not match the relational-schema/v1 content")
    if store is not None and (evaluation_id != store.evaluation_id or data["inputHash"] != store.snapshot()["inputHash"]):
        raise ValueError("input does not belong to the frozen evaluation input")
    folder = Path(__file__).parent
    resources = {name: (folder / name).read_text(encoding="utf-8") for name in RESOURCES}
    resources["workflow_io.py"] = Path(workflow_io.__file__).read_text(encoding="utf-8")
    common = {"evaluationId": evaluation_id, "source": data["source"], "inputHash": data["inputHash"],
              "producer": {"service": SERVICE, "version": VERSION, "resourceHash": content_hash(resources)}}
    if from_graph:
        schema = map_graph(data["graph"])
        result = {"schema": "relational-schema/v1", **common, "graphHash": data["graphHash"], **schema}
        result["schemaHash"] = content_hash(result)
        mode = "map"
        summary = f"{len(schema['tables'])} Tabellen abgeleitet, {len(schema['notTransferred'])} Elemente nicht übertragen"
    else:
        tables = apply_review(data["tables"], payload["review"]) if "review" in payload else data["tables"]
        result = {"schema": "relational-sql/v1", **common, "schemaHash": data["schemaHash"], "tables": tables,
                  "sql": {dialect: render({"tables": tables}, dialect) for dialect in DIALECTS}}
        mode = "render"
        summary = f"SQL für {len(data['tables'])} Tabellen erzeugt: {', '.join(DIALECTS)}"
    return {"schemaVersion": 1, "schema": "workflow-result/v1", "status": "ok", "capability": SERVICE, "mode": mode,
            "summary": summary, "result": result}


def packed_input() -> dict | None:
    """A reviewed schema arrives with the request, because its first run and workspace have ended."""
    encoded = os.environ.get("EVALUATION_INPUT_GZIP_BASE64")
    if encoded is None:
        return None
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(encoded, validate=True))) as packed:
        raw = packed.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("the reviewed schema is too large")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("a JSON object is required")
    return value


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path, help="Read one request JSON file instead of env/stdin")
    cli.add_argument("--output", type=Path, help="Write result JSON to a file instead of stdout")
    args = cli.parse_args()
    try:
        store = workspace() if os.environ.get("WORKFLOW_EVALUATION_ID") else None
        write_output(run(packed_input() or read_input(args.input), store), args.output)
        return 0
    except (ValueError, TypeError, KeyError, OSError, EOFError) as error:
        print(f"[{SERVICE}] invalid input: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
