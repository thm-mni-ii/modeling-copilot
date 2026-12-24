#!/usr/bin/env python3
"""Find where a database design reaches its limits: from the schema alone, or also from stored and rejected rows."""
import argparse
import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import sys

from data import DataCheck
from normal_forms import analyze
from reasons import explain
from structure import check_structure
import workflow_io
from workflow_io import identifier, read_input, write_output

SERVICE = "design-check"
VERSION = "1.4.0"
RESOURCES = ("main.py", "structure.py", "data.py", "normal_forms.py", "reasons.py")
STAGES = ("structure", "data")
MAX_INPUT_BYTES = 32 * 1024 * 1024


def content_hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def run(request: dict) -> dict:
    """Both stages start with the structure, so a suspicion keeps its ID when the rows are checked later."""
    if request.get("schema") != "design-check-request/v1" or request.get("stage") not in STAGES or not isinstance(request.get("tables"), list):
        raise ValueError("a design-check-request/v1 with a stage and tables is required")
    stage, tables = request["stage"], request["tables"]
    findings, rejections = check_structure(tables), []
    if stage == "data":
        findings, rejections = DataCheck(tables, request["rows"], request["rejected"], findings).run()
    rows = request["rows"] if stage == "data" else {}
    normal_forms = [analyze(table, rows.get(table["name"], []), findings) for table in tables]
    violations = {form["table"]: form["violations"] for form in normal_forms}
    by_name = {table["name"]: table for table in tables}
    for item in findings:
        item["basis"] = explain(item, by_name[item["table"]], violations[item["table"]])
    folder = Path(__file__).parent
    resources = {name: (folder / name).read_text(encoding="utf-8") for name in RESOURCES}
    resources["workflow_io.py"] = Path(workflow_io.__file__).read_text(encoding="utf-8")
    result = {"schema": "design-check/v1", "requestId": identifier(request.get("requestId")), "stage": stage, "tablesHash": content_hash(tables),
              "findings": findings, "rejections": rejections, "normalForms": normal_forms,
              "producer": {"service": SERVICE, "version": VERSION, "resourceHash": content_hash(resources)}}
    confirmed = sum(item["status"] == "confirmed" for item in findings)
    summary = f"{len(findings)} Verdachtsstellen" if stage == "structure" else f"{confirmed} von {len(findings)} Befunden an den Daten bestätigt"
    return {"schemaVersion": 1, "schema": "workflow-result/v1", "status": "ok", "capability": SERVICE, "mode": stage, "summary": summary, "result": result}


def packed_input() -> dict | None:
    encoded = os.environ.get("EVALUATION_INPUT_GZIP_BASE64")
    if encoded is None:
        return None
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(encoded, validate=True))) as packed:
        raw = packed.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("the request is too large")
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
        write_output(run(packed_input() or read_input(args.input)), args.output)
        return 0
    except (ValueError, TypeError, KeyError, OSError, EOFError) as error:
        print(f"[{SERVICE}] invalid input: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
