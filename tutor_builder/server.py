"""Loopback-only developer preview; not the authenticated THM session server."""
import json
import threading
import time
import uuid
from contextlib import asynccontextmanager

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from modeling_agents.models import load_model_specs
from modeling_agents.tools import TOOLS
from .diagnostics import execution_evidence
from .factory import HOME, build, default_definition, dump_subagent, dumps, persistence, subagent_catalog, thread_id, validate, validate_subagent
from .skill_library import catalog as skill_catalog, create as create_skill, files as skill_files, selected_documents
from .preview_models import resolve_model
from .routing import AUTO, Decision, assess_complexity, choose_model, load_policy

LOCK = threading.Lock()
JOBS = {}
DB = {}


@asynccontextmanager
async def lifespan(app):
    with persistence() as (saver, routes):
        DB.update(saver=saver, routes=routes)
        try:
            yield
        finally:
            DB.clear()


app = FastAPI(title="Agent Definition Builder", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def same_origin(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and origin not in ("http://127.0.0.1:8092", "http://localhost:8092"):
            return Response("Cross-origin write rejected", status_code=403)
    return await call_next(request)


class DefinitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition: dict


class Turn(DefinitionInput):
    learner: str = Field(min_length=1, max_length=100)
    conversation: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=12000)


@app.get("/")
def index():
    return FileResponse(HOME / "index.html")


@app.get("/api/config")
def config():
    specs = load_model_specs()
    policy = load_policy(specs)
    return {"definition": default_definition(), "models": list(specs), "test_models": [name for name, spec in specs.items() if spec.provider == "fake"],
            "tools": list(TOOLS),
            "subagents": list(subagent_catalog().values()), "skills": list(skill_catalog().values()), "automatic_candidates": sorted(policy.ids)}


@app.post("/api/validate")
def check(body: DefinitionInput):
    try:
        data = validate(body.definition)
        if data["model"] == AUTO or any(s.get("model") == AUTO for s in data.get("subagents", [])):
            load_policy(load_model_specs())
        return {"definition": data, "message": "Definition is valid."}
    except Exception as e:
        raise HTTPException(400, str(e)) from e


def _export(format, data, yaml_text, filename):
    if format not in ("yaml", "json"):
        raise HTTPException(400, "Choose yaml or json.")
    text = yaml_text if format == "yaml" else json.dumps(data, indent=2)
    return Response(text, media_type="application/json" if format == "json" else "application/yaml",
                    headers={"Content-Disposition": f'attachment; filename="{filename}.{format}"'})


@app.post("/api/export/{format}")
def export(format: str, body: DefinitionInput):
    data = check(body)["definition"]
    return _export(format, data, dumps(data), "agent-definition")


async def _load_file(request: Request, validator):
    raw = await request.body()
    if len(raw) > 100000:
        raise HTTPException(400, "Definition is too large.")
    try:
        return {"definition": validator(yaml.safe_load(raw.decode("utf-8-sig")))}
    except Exception as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/import")
async def import_config(request: Request):
    return await _load_file(request, validate)


@app.post("/api/subagents/import")
async def import_subagent(request: Request):
    return await _load_file(request, validate_subagent)


@app.post("/api/subagents/export/{format}")
def export_subagent(format: str, body: DefinitionInput):
    try:
        data = validate_subagent(body.definition)
        return _export(format, data, dump_subagent(data), data["name"])
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


class SkillInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    description: str
    instructions: str


@app.post("/api/skills")
def save_skill(body: SkillInput):
    if not LOCK.acquire(blocking=False):
        raise HTTPException(409, "Wait for the current generation.")
    try:
        return create_skill(**body.model_dump())
    except (ValueError, OSError) as exc:
        raise HTTPException(400, str(exc)) from exc
    finally:
        LOCK.release()


def session_model(selection, *, session, task, policy, assess, routes):
    if selection != AUTO:
        return choose_model(selection, policy=policy, task=task, assess=assess)
    record = routes.find_one({"_id": session})
    if record:
        choice = Decision(**record["decision"])
        if choice.model not in policy.ids:
            raise ValueError("The session's automatic model was removed from the routing policy. Start a new conversation.")
        return Decision(choice.model, AUTO, "Session model reused.", choice.complexity)
    choice = choose_model(selection, policy=policy, task=task, assess=assess)
    # Store only the model decision, never the input text or credentials.
    routes.update_one({"_id": session}, {"$setOnInsert": {"decision": choice.as_dict()}}, upsert=True)
    return choice


def run_job(key, body):
    try:
        data = validate(body.definition)
        needs_policy = data["model"] == AUTO or any(s.get("model") == AUTO for s in data.get("subagents", []))
        policy = load_policy(load_model_specs()) if needs_policy else None
        documents = selected_documents(data)
        session = thread_id(body.learner, data, body.conversation, documents)
        assess = lambda model_id, task: assess_complexity(resolve_model, model_id, task)
        decision = session_model(data["model"], session=session, task=body.message, policy=policy,
                                 assess=assess, routes=DB["routes"])
        trace = [{"agent": data["name"], **decision.as_dict()}]
        graph = build(data, checkpointer=DB["saver"], main_decision=decision, trace=trace, policy=policy, resolver=resolve_model, assess=assess, relay_single_task=True)
        config = {"configurable": {"thread_id": session}, "recursion_limit": 60}
        before = graph.get_state(config)
        before_ids = {getattr(m, "id", None) for m in before.values.get("messages", [])}
        result = graph.invoke({"messages": [HumanMessage(body.message)], "files": skill_files(data, documents)}, config)
        if graph.get_state(config).interrupts:
            raise ValueError("Unexpected interrupted execution; this preview supports allow/deny permissions.")
        messages = result.get("messages", [])
        replies = [m for m in messages if isinstance(m, AIMessage) and not m.tool_calls and m.text.strip() and m.id not in before_ids]
        if not replies:
            raise ValueError("No fresh agent reply was produced.")
        evidence = execution_evidence(messages, before_ids, trace)
        declared = {subagent["name"] for subagent in data.get("subagents", [])}
        if declared and not any(
            row["tool"] == "task" and row.get("specialist") in declared and row["status"] == "success"
            for row in evidence["tool_results"]
        ):
            raise ValueError("No declared specialist completed a native task for this turn.")
        JOBS[key].update(reply=replies[-1].text, evidence=evidence,
                         seconds=round(time.time() - JOBS[key]["started"], 1), status="complete")
    except Exception as e:
        JOBS[key].update(error=f"{type(e).__name__}: {e}", seconds=round(time.time() - JOBS[key]["started"], 1), status="failed")
    finally:
        LOCK.release()


@app.post("/api/turn")
def turn(body: Turn):
    check(body)
    if not body.message.strip():
        raise HTTPException(400, "Enter a student message.")
    if not LOCK.acquire(blocking=False):
        raise HTTPException(409, "One local generation is already running.")
    key = uuid.uuid4().hex
    JOBS[key] = {"status": "running", "started": time.time()}
    for old in list(JOBS)[:-30]:
        JOBS.pop(old, None)
    threading.Thread(target=run_job, args=(key, body), daemon=True).start()
    return {"job": key}


@app.get("/api/jobs/{key}")
def job(key: str):
    if key not in JOBS:
        raise HTTPException(404, "Unknown job.")
    return dict(JOBS[key])


def main():
    import os
    import uvicorn
    if not os.environ.get("TUTOR_NO_BROWSER"):
        def open_when_ready():
            import urllib.request
            import webbrowser
            for _ in range(60):
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8092/api/config", timeout=1) as response:
                        if response.status == 200:
                            webbrowser.open("http://127.0.0.1:8092")
                            return
                except Exception:
                    time.sleep(.5)
        threading.Thread(target=open_when_ready, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=8092)


if __name__ == "__main__":
    main()
