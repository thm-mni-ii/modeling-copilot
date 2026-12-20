"""Loopback-only tutor authoring and preview tool inside the shared agents component."""

import argparse
import asyncio
import json
import os
import threading
import time
import urllib.request
import uuid
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import uvicorn
import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .authoring import DefinitionStore, parse_definition, render_definition, validate_authored_definition
from .builder import build_agent
from .definitions import Definition, definition_document, definition_hash, load_definition
from .models import _expand, load_model_specs
from .settings import Settings
from .tools import TOOLS
from .tutor_context import TutorContext
from .tutor_demo import DemoSession
from .learner_memory import LearnerMemory
from .tutor_response import tutor_response_schema
from .governance import mechanical_issues
from langgraph.types import Command

STATIC = Path(__file__).with_name("authoring_ui")


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=200000)
    format: Literal["json", "yaml"]


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition: Definition
    learner_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,60}$")
    context: TutorContext
    message: str = Field(min_length=1, max_length=10000)


class TurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=10000)
    context: TutorContext | None = None


class EducatorDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interrupt_id: str
    decision: dict

class NoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    learner_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,60}$")
    namespace: str = Field(default="modeling", pattern=r"^[a-z][a-z0-9_-]{0,39}$")
    concept: str = Field(min_length=1, max_length=120)
    observation: str = Field(min_length=1, max_length=1000)
    source: Literal["student_report", "educator", "diagnostic_tool", "tutor_observation"]
    retention_days: int = Field(default=90, ge=1, le=365)
    approved: Literal[True]

def create_app(storage: Path | None = None) -> FastAPI:
    sessions = {}
    gate = asyncio.Lock()
    store = DefinitionStore(storage or Settings.from_env().agents_home.parent / ".local/tmp/tutor-builder/definitions")

    memory = LearnerMemory(store.root.parent / "learner-memory.sqlite3")

    @asynccontextmanager
    async def lifespan(app):
        yield
        tasks = [entry["task"] for entry in sessions.values() if entry.get("task") and not entry["task"].done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(title="THM Tutor Builder", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.middleware("http")
    async def local_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        port = request.url.port or 80
        allowed = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
        if origin is not None and origin not in allowed:
            return Response("Requests must originate from the local builder.", status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(ValueError)
    async def invalid_value(request, error):
        return Response(json.dumps({"detail": str(error)}), media_type="application/json", status_code=422)

    @app.get("/", include_in_schema=False)
    async def homepage():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/api/catalog")
    async def catalog():
        models = []
        for id, spec in load_model_specs().items():
            try:
                expanded = _expand(spec)
                ready = True
                actual_model = expanded.model or id
            except ValueError:
                ready = False
                actual_model = None
            models.append({"id": id, "provider": spec.provider, "configured": ready,
                           "actual_model": actual_model, "preview_supported": ready and spec.provider != "fake"})
        return {"models": models, "tools": [{"name": name, "description": tool.description} for name, tool in TOOLS.items()],
                "default_definition": definition_document(load_definition("adaptive-modeling-tutor")),
                "governed_definition": definition_document(load_definition("governed-modeling-tutor")),
                "scenarios": json.loads((Settings.from_env().agents_home / "demo/tutor-cases.json").read_text(encoding="utf-8"))["cases"]}

    @app.post("/api/definitions/validate")
    async def validate(definition: Definition):
        validate_authored_definition(definition)
        return {"definition": definition_document(definition), "hash": definition_hash(definition)}

    @app.post("/api/definitions/import")
    async def import_definition(request: ImportRequest):
        try:
            definition = parse_definition(request.text, request.format)
        except (ValueError, yaml.YAMLError) as error:
            raise HTTPException(422, "The file is not a valid tutor definition: " + str(error)) from error
        return {"definition": definition_document(definition), "hash": definition_hash(definition)}

    @app.post("/api/definitions/export/{format}")
    async def export_definition(format: Literal["json", "yaml"], definition: Definition):
        content = render_definition(definition, format)
        media = "application/json" if format == "json" else "application/yaml"
        return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{definition.id}.{format}"', "X-Definition-Hash": definition_hash(definition)})

    @app.post("/api/definitions", status_code=201)
    async def save_definition(definition: Definition):
        try:
            return store.save(definition)
        except FileExistsError as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/api/definitions")
    async def saved_definitions():
        return store.list()

    @app.get("/api/definitions/{id}/versions/{version}")
    async def saved_definition(id: str, version: int):
        try:
            definition = store.read(id, version)
        except FileNotFoundError as error:
            raise HTTPException(404, "Saved definition not found.") from error
        return {"definition": definition_document(definition), "hash": definition_hash(definition)}

    def require_preview(id):
        if id not in sessions:
            raise HTTPException(404, "This local test session is no longer available. Start a new test.")
        return sessions[id]

    async def execute(entry, message, context):
        entry["state"] = "running"
        entry["runtime"].run_state = "running"
        entry["started"] = time.monotonic()
        start = len(entry["runtime"].recorded_events)
        try:
            await asyncio.wait_for(entry["runtime"]._run(str(uuid.uuid4()), message, context), timeout=900 if (entry["runtime"].definition.policy or entry["runtime"].definition.subagents) else 180)
            events = entry["runtime"].recorded_events[start:]
            if entry["runtime"].run_state == "waiting_approval":
                entry["state"] = "waiting_approval"
            elif any(event["type"] == "run_failed" for event in events):
                entry["state"] = "failed"
            elif any(event["type"] == "run_cancelled" for event in events):
                entry["state"] = "cancelled"
            else:
                entry["state"] = "idle"
        except (asyncio.TimeoutError, asyncio.CancelledError):
            entry["state"] = "cancelled"
        except Exception as error:
            entry["state"] = "failed"
            entry["runtime"].recorded_events.append({"type": "run_failed", "data": {"error": str(error)}})
        finally:
            entry["elapsed"] = round(time.monotonic() - entry["started"], 2)

    def reject_busy():
        if any(entry["state"] in {"queued", "running"} for entry in sessions.values()):
            raise HTTPException(409, "A local test is already running. Wait for it or cancel it.")

    async def enqueue(entry, message, context):
        if not isinstance(message, Command) and not message.strip():
            raise HTTPException(422, "Enter a student message.")
        entry["state"] = "queued"
        if not isinstance(message, Command):
            entry["runtime"].recorded_events.append({"type": "user_message", "data": {"text": message.strip()}})
        entry["task"] = asyncio.create_task(execute(entry, message if isinstance(message, Command) else message.strip(), context))

    @app.post("/api/previews", status_code=202)
    async def new_preview(request: PreviewRequest):
        definition = validate_authored_definition(request.definition)
        context = TutorContext.model_validate(request.context.model_dump(mode="json"))
        if not request.message.strip():
            raise HTTPException(422, "Enter a student message.")
        spec = load_model_specs()[definition.model]
        if spec.provider == "fake":
            raise HTTPException(422, "Choose a real configured model for a tutoring test.")
        _expand(spec)
        async with gate:
            reject_busy()
            while len(sessions) >= 20:
                removable = next((id for id, entry in sessions.items() if entry["state"] not in {"queued", "running"}), None)
                if removable is None:
                    raise HTTPException(409, "No local test slot is available.")
                del sessions[removable]
            id = str(uuid.uuid4())
            if definition.memory and definition.memory.enabled and not request.learner_id:
                raise HTTPException(422, "Enter a fictional learner ID to use persistent notes.")
            owner = "local:" + request.learner_id if request.learner_id else None
            agent = build_agent(definition, checkpointer=InMemorySaver(), learner_id=owner, learner_memory=memory)
            sessions[id] = {"runtime": DemoSession(definition, agent, id), "definition_hash": definition_hash(definition), "state": "idle", "elapsed": 0, "owner": owner}
            await enqueue(sessions[id], request.message, context)
        return {"id": id, "definition_hash": sessions[id]["definition_hash"]}

    @app.post("/api/previews/{id}/turns", status_code=202)
    async def preview_turn(id: str, request: TurnRequest):
        async with gate:
            entry = require_preview(id)
            reject_busy()
            if entry["state"] in {"waiting_approval", "cancelled", "failed"}:
                raise HTTPException(409, "Resolve educator approval, or start a fresh test after failure/cancellation.")
            if len(entry["runtime"].recorded_events) > 2000:
                raise HTTPException(409, "Start a new local test session.")
            await enqueue(entry, request.message, request.context)
        return {"id": id, "definition_hash": entry["definition_hash"]}

    @app.get("/api/previews/{id}")
    async def preview_status(id: str):
        entry = require_preview(id)
        events = [{"type": event["type"], "data": event["data"]} for event in entry["runtime"].recorded_events if event["type"] in {"user_message", "message", "run_failed", "run_cancelled"}]
        pending=[]
        if entry["state"] == "waiting_approval":
            snapshot=await entry["runtime"].agent.aget_state(entry["runtime"].config)
            pending=[{"id":item.id,"value":item.value} for item in snapshot.interrupts]
        return {"id": id, "state": entry["state"], "definition_hash": entry["definition_hash"], "elapsed_seconds": entry["elapsed"], "events": events, "approvals":pending}

    @app.post("/api/previews/{id}/approvals", status_code=202)
    async def resolve_approval(id: str, request: EducatorDecision):
        # This is a loopback educator workbench. Production must authorize the reviewer.
        async with gate:
            entry=require_preview(id)
            reject_busy()
            if entry["state"] != "waiting_approval":
                raise HTTPException(409, "No approval is pending.")
            runtime=entry["runtime"]
            snapshot=await runtime.agent.aget_state(runtime.config)
            pending={item.id:item.value for item in snapshot.interrupts}
            if request.interrupt_id not in pending:
                raise HTTPException(409, "Approval already resolved or belongs to a different session.")
            value=pending[request.interrupt_id]
            decision=request.decision
            if value.get("kind") == "tutor_reply":
                if decision.get("type") not in {"approve","edit","reject"}:
                    raise HTTPException(422,"Select approve, edit or reject.")
                if decision["type"] in {"edit", "approve"}:
                    candidate=tutor_response_schema(runtime.definition.tutoring).model_validate({
                        **value["draft"], **({"tutor_reply":decision.get("text","")} if decision["type"]=="edit" else {})})
                    issues=mechanical_issues(candidate,snapshot.values,runtime.definition.policy.max_reply_words if runtime.definition.policy else 90)
                    if issues:
                        raise HTTPException(422,"Shorten or edit the draft before releasing: "+" ".join(issues))
            else:
                calls=value.get("action_requests",[])
                decisions=decision.get("decisions",[])
                if len(decisions)!=len(calls) or any(d.get("type") not in {"approve","reject"} for d in decisions):
                    raise HTTPException(422,"Supply one approve/reject decision per proposed tool call.")
            await enqueue(entry, Command(resume={request.interrupt_id:decision}), None)
        return {"id":id}

    @app.get("/api/learners/{learner_id}/notes")
    async def learner_notes(learner_id: str, namespace: str="modeling"):
        return memory.list("local:"+learner_id, namespace, 50)

    @app.post("/api/learner-notes", status_code=201)
    async def save_note(request: NoteRequest):
        owner="local:"+request.learner_id
        id=memory.add(owner,request.namespace,request.concept,request.observation,request.source,
                      "educator-entry",request.retention_days,uuid.uuid4().hex)
        memory.audit(owner,request.namespace,"educator_note_approved",{"id":id,"source":request.source})
        return {"id":id}

    @app.delete("/api/learners/{learner_id}/notes/{note_id}")
    async def delete_note(learner_id: str, note_id: str, namespace: str="modeling"):
        if not memory.delete("local:"+learner_id,namespace,note_id):
            raise HTTPException(404,"Note not found for this learner.")
        memory.audit("local:"+learner_id,namespace,"note_deleted",{"id":note_id})
        return {"deleted":True}

    @app.get("/api/learners/{learner_id}/audit")
    async def learner_audit(learner_id: str, namespace: str="modeling"):
        return memory.audit_list("local:"+learner_id,namespace)

    @app.post("/api/previews/{id}/cancel")
    async def cancel_preview(id: str):
        entry = require_preview(id)
        if entry.get("task") and not entry["task"].done():
            entry["task"].cancel()
            await asyncio.gather(entry["task"], return_exceptions=True)
        entry["state"] = "cancelled"
        entry["runtime"].run_state = "cancelled"
        return {"id": id, "state": entry["state"]}

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8091)
    parser.add_argument("--open-browser", action="store_true")
    args = parser.parse_args()
    if args.open_browser:
        def open_when_ready():
            url = f"http://127.0.0.1:{args.port}/"
            for attempt in range(40):
                try:
                    with urllib.request.urlopen(url, timeout=1):
                        webbrowser.open(url)
                    return
                except OSError:
                    time.sleep(0.25)
        threading.Thread(target=open_when_ready, daemon=True).start()
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
