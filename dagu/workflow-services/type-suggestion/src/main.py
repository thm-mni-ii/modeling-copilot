#!/usr/bin/env python3
"""Suggest a data type for every column whose type the diagram does not state."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import language_model
import workflow_io
from workflow_io import Workspace, identifier, read_input, workspace, write_output

SERVICE = "type-suggestion"
VERSION = "1.1.0"
RESOURCES = ("main.py", "language_model.py")
# Keeps question and answer within the context of the model.
MAX_COLUMNS = 25
MAX_LABEL = 100
# Later tables get no question about fixed lengths, so that the step ends before its limit of 600 seconds.
LENGTH_SECONDS = 240
NAMES = {"text": "varchar", "timestamp": "datetime"}


def content_hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def questions(table: dict) -> list[tuple[dict, str]]:
    """Open columns with the wording from the diagram; equal wordings fall back to the unique column name."""
    result, seen = [], set()
    for column in table["columns"]:
        if column["typeSource"] == "open":
            label = " ".join(column["label"].split())[:MAX_LABEL] or column["name"]
            label = column["name"] if label in seen else label
            seen.add(label)
            result.append((column, label))
    return result


def suggest(schema: dict) -> list[dict]:
    result, started = [], time.monotonic()
    for table in schema["tables"]:
        label = " ".join(table["label"].split())[:MAX_LABEL] or table["name"]
        open_columns = questions(table)
        for start in range(0, len(open_columns), MAX_COLUMNS):
            part = open_columns[start:start + MAX_COLUMNS]
            try:
                language_model.start()
                answers = language_model.ask(label, [text for _column, text in part])
            except (OSError, ValueError, KeyError, RuntimeError) as error:
                # Without an answer the column becomes varchar and has to be checked by a person.
                print(f"[{SERVICE}] no suggestion for {table['name']}: {error}", file=sys.stderr)
                answers = [("text", None)] * len(part)
            texts = [text for (_column, text), (kind, confidence) in zip(part, answers) if kind == "text" and confidence is not None]
            lengths = {}
            if texts and time.monotonic() - started < LENGTH_SECONDS:
                try:
                    lengths = dict(zip(texts, language_model.fixed_lengths(label, texts)))
                except (OSError, ValueError, KeyError, RuntimeError) as error:
                    print(f"[{SERVICE}] no fixed lengths for {table['name']}: {error}", file=sys.stderr)
            for (column, text), (kind, confidence) in zip(part, answers):
                length = lengths.get(text) if kind == "text" else None
                result.append({"table": table["name"], "column": column["name"], "type": "char" if length else NAMES.get(kind, kind),
                               "length": length or (255 if kind == "text" else None),
                               "confidence": None if confidence is None else round(confidence, 4),
                               # Too short a CHAR rejects data, and 6 of 15 measured lengths were wrong.
                               "check": bool(length) or confidence is None or confidence < language_model.CHECK_BELOW})
    return result


def run(payload: dict, store: Workspace | None = None) -> dict:
    data = payload.get("result")
    if (payload.get("schema") != "workflow-result/v1" or payload.get("schemaVersion") != 1 or payload.get("status") != "ok"
            or not isinstance(data, dict) or data.get("schema") != "relational-schema/v1"):
        raise ValueError("a successful workflow-result/v1 with a relational-schema/v1 is required")
    evaluation_id = identifier(data.get("evaluationId"))
    if data.get("schemaHash") != content_hash({field: value for field, value in data.items() if field != "schemaHash"}):
        raise ValueError("schema hash does not match the relational-schema/v1 content")
    if store is not None and (evaluation_id != store.evaluation_id or data["inputHash"] != store.snapshot()["inputHash"]):
        raise ValueError("input does not belong to the frozen evaluation input")
    folder = Path(__file__).parent
    resources = {name: (folder / name).read_text(encoding="utf-8") for name in RESOURCES}
    resources["workflow_io.py"] = Path(workflow_io.__file__).read_text(encoding="utf-8")
    suggestions = suggest(data)
    unsure = sum(item["check"] for item in suggestions)
    result = {"schema": "column-types/v1", "evaluationId": evaluation_id, "inputHash": data["inputHash"], "schemaHash": data["schemaHash"],
              "producer": {"service": SERVICE, "version": VERSION, "resourceHash": content_hash(resources), "model": language_model.MODEL},
              "checkBelow": language_model.CHECK_BELOW, "columns": suggestions}
    return {"schemaVersion": 1, "schema": "workflow-result/v1", "status": "ok", "capability": SERVICE, "mode": "suggest",
            "summary": f"{len(suggestions)} Typen vorgeschlagen, {unsure} davon bitte prüfen", "result": result}


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path, help="Read one request JSON file instead of env/stdin")
    cli.add_argument("--output", type=Path, help="Write result JSON to a file instead of stdout")
    args = cli.parse_args()
    try:
        store = workspace() if os.environ.get("WORKFLOW_EVALUATION_ID") else None
        write_output(run(read_input(args.input), store), args.output)
        return 0
    except (ValueError, TypeError, KeyError, OSError) as error:
        print(f"[{SERVICE}] invalid input: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
