#!/usr/bin/env python3
"""Write test data for the tables of one database, or word a task about them, with a language model."""
import argparse
import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import sys

import design_task
import generator
import language_model
import workflow_io
from workflow_io import identifier, read_input, write_output

SERVICE = "test-data"
VERSION = "1.7.0"
RESOURCES = ("main.py", "generator.py", "design_task.py", "language_model.py")
MAX_INPUT_BYTES = 8 * 1024 * 1024
# The workflow waits 60 minutes.
MAX_SECONDS = 55 * 60
# A person is waiting, and the case can also be posed without it.
MAX_TASK_SECONDS = 5 * 60


def content_hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def produced_by(conversation: language_model.Conversation, seed: int) -> dict:
    folder = Path(__file__).parent
    resources = {name: (folder / name).read_text(encoding="utf-8") for name in RESOURCES}
    resources["workflow_io.py"] = Path(workflow_io.__file__).read_text(encoding="utf-8")
    model = {"name": conversation.model, "url": language_model.AI_SERVER_URL} if conversation.model else language_model.LOCAL_MODEL
    return {"service": SERVICE, "version": VERSION, "resourceHash": content_hash(resources), "model": model, "temperature": language_model.TEMPERATURE, "seed": seed}


def write_rows(request: dict, conversation: language_model.Conversation) -> tuple[str, dict]:
    tables, texts = request["tables"], {"today": request["today"], "task": request["task"], "wishes": request["wishes"]}
    plan = generator.make_plan(conversation.ask, tables, size=request["rows"], **texts)
    rows = generator.generate(conversation.ask, tables, plan, seed=request["seed"], existing=request["existing"], **texts)
    # A list, because the output sorts names and referenced tables have to be filled first.
    return (f"{sum(map(len, rows.values()))} Zeilen für {len(rows)} Tabellen erzeugt",
            {"schema": "test-data/v1", "plan": plan, "tables": [{"name": table["name"], "rows": rows[table["name"]]} for table in generator.order(tables)]})


def word_task(request: dict, conversation: language_model.Conversation) -> tuple[str, dict]:
    texts, attempts = design_task.word(conversation.ask, request["case"], request["task"])
    return "Aufgabe formuliert" if texts else "Keine brauchbare Formulierung", {"schema": "design-task/v1", "texts": texts, "attempts": attempts}


# Both use the shared AI server, so one service answers them one after another: capability, time limit, what to do.
REQUESTS = {"test-data-request/v1": ("test-data", MAX_SECONDS, write_rows), "design-task-request/v1": ("design-task", MAX_TASK_SECONDS, word_task)}


def run(request: dict) -> dict:
    if request.get("schema") not in REQUESTS or not (request.get("tables") or request.get("case")):
        raise ValueError("a test-data-request/v1 with tables or a design-task-request/v1 with a case is required")
    request_id = identifier(request.get("requestId"))
    capability, seconds, work = REQUESTS[request["schema"]]
    conversation = language_model.Conversation(request["seed"], seconds, request["model"])
    try:
        if conversation.model is None:
            language_model.start()
        summary, result = work(request, conversation)
    finally:
        language_model.stop()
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
