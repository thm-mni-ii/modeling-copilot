#!/usr/bin/env python3
"""Write test data for the tables of one database, or word what the check of its design found, with a language model."""
import argparse
import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import sys

import evidence
import generator
import language_model
import workflow_io
from workflow_io import identifier, read_input, write_output

SERVICE = "test-data"
VERSION = "2.4.0"
RESOURCES = ("main.py", "generator.py", "evidence.py", "language_model.py")
MAX_INPUT_BYTES = 8 * 1024 * 1024
# Rows need a model, so there is time to load one; each workflow waits a little longer. The evidence is also useful without the
# wording, which nobody should wait long for.
MAX_ROWS_SECONDS = 15 * 60
MAX_WORDING_SECONDS = 60


def content_hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def produced_by(conversation: language_model.Conversation, seed: int) -> dict:
    folder = Path(__file__).parent
    resources = {name: (folder / name).read_text(encoding="utf-8") for name in RESOURCES}
    resources["workflow_io.py"] = Path(workflow_io.__file__).read_text(encoding="utf-8")
    model = {"name": conversation.model, "url": language_model.AI_SERVER_URL}
    return {"service": SERVICE, "version": VERSION, "resourceHash": content_hash(resources), "model": model, "temperature": language_model.TEMPERATURE, "seed": seed}


def write_rows(request: dict, conversation: language_model.Conversation) -> tuple[str, dict]:
    rows, trials, dropped = generator.generate(conversation.ask, request["tables"], today=request["today"], size=request["rows"], task=request["task"], wishes=request["wishes"],
                                              critical=request["critical"], many=request["many"], existing=request["existing"])
    # A list, because the output sorts names and referenced tables have to be filled first.
    return (f"{sum(map(len, rows.values()))} Zeilen für {len(rows)} Tabellen erzeugt",
            {"schema": "test-data/v2", "trials": trials, "dropped": dropped, "tables": [{"name": table["name"], "rows": rows[table["name"]]} for table in generator.order(request["tables"])]})


def word_evidence(request: dict, conversation: language_model.Conversation) -> tuple[str, dict]:
    texts, refused = evidence.word(conversation.ask, request["items"], request["tables"], request["task"])
    return f"{len(texts)} von {len(request['items'])} Einträgen formuliert", {"schema": "design-evidence/v1", "texts": texts, "refused": refused}


# Both use the shared AI server, so one service answers them one after another: capability, time limit, what to do.
REQUESTS = {"test-data-request/v2": ("test-data", MAX_ROWS_SECONDS, write_rows), "design-evidence-request/v1": ("design-evidence", MAX_WORDING_SECONDS, word_evidence)}


def run(request: dict) -> dict:
    if request.get("schema") not in REQUESTS or not request.get("tables"):
        raise ValueError(f"a request with tables is required: {', '.join(REQUESTS)}")
    request_id = identifier(request.get("requestId"))
    capability, seconds, work = REQUESTS[request["schema"]]
    conversation = language_model.Conversation(request["seed"], seconds, request["models"])
    summary, result = work(request, conversation)
    result |= {"requestId": request_id, "usage": conversation.usage, "producer": produced_by(conversation, request["seed"])}
    return {"schemaVersion": 1, "schema": "workflow-result/v1", "status": "ok", "capability": capability, "mode": "generate", "summary": summary, "result": result}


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
    except (ValueError, TypeError, KeyError, OSError, EOFError, RuntimeError) as error:
        print(f"[{SERVICE}] {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
