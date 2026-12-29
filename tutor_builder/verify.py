"""Deterministic architecture checks; no hosted model calls or quality claims."""
import copy
import json
import os
import sys
import uuid
from unittest.mock import patch

import yaml
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from pymongo import MongoClient

from modeling_agents.settings import Settings
from .diagnostics import execution_evidence
from .factory import build, default_definition, dump_subagent, dumps, persistence, subagent_catalog, validate, validate_subagent
from .skill_library import catalog as skill_catalog, files as skill_files, create as create_skill
from .routing import AUTO, Candidate, Decision, RoutingPolicy, choose_model, assess_complexity


def fixture_policy():
    # Synthetic rates for deterministic logic tests only, not provider prices.
    return RoutingPolicy([Candidate("local", "simple", 1, 1),
                          Candidate("router", "complex", 10, 10)], "local")


def fixture_assess(model, task):
    assert model == "local"
    return "complex" if "complex" in task.lower() else "simple"


class ScriptedModel(BaseChatModel):
    """Native graph uses these deterministic chat models; not real teaching LLMs."""
    registry_id: str

    @property
    def _llm_type(self):
        return "architecture-fixture"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        last = messages[-1]
        text = last.text
        if isinstance(last, ToolMessage):
            reply = AIMessage(content="MAIN " + self.registry_id + " / " + text)
        elif isinstance(last, HumanMessage) and text.startswith("DELEGATED:"):
            reply = AIMessage(content=f"SUBAGENT {self.registry_id}: {text}")
        elif isinstance(last, HumanMessage):
            skill = "sql_tutor" if "SQL" in text else "coding_tutor" if "coding" in text else "modeling_tutor"
            reply = AIMessage(content="", tool_calls=[{
                "name": "task", "args": {"subagent_type": skill, "description": "DELEGATED: " + text}, "id": uuid.uuid4().hex,
            }])
        else:
            reply = AIMessage(content="Fixture ordinary response")
        return ChatResult(generations=[ChatGeneration(message=reply)])


def resolver(model_id):
    return ScriptedModel(registry_id=model_id)


def expect_error(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Expected validation error.")


def check_definition():
    data = default_definition()
    assert data == validate(yaml.safe_load(dumps(data)))
    assert data == validate(json.loads(json.dumps(data)))
    catalog = subagent_catalog()
    for skill in catalog.values():
        assert skill == validate_subagent(yaml.safe_load(dump_subagent(skill)))
    # The shipped defaults are portable snapshots, not live references.
    # A maintainer updating an example should update both versions.
    for skill in data.get("subagents", []):
        if skill["name"] in catalog:
            assert skill == catalog[skill["name"]], f"Update example snapshot for {skill['name']}."
    assert all("system_prompt" in x and not ({"memory", "interrupt_on"} & set(x)) for x in [data, *data["subagents"]])
    for key in ("skills", "custom_workflow", "api_key"):
        expect_error(lambda: validate(dict(data, **{key: []})))
    extra = copy.deepcopy(data)
    extra["subagents"].append(dict(extra["subagents"][0]))
    expect_error(lambda: validate(extra))
    expect_error(lambda: validate_subagent(dict(data["subagents"][0], model="nonexistent")))
    assert set(s["name"] for s in data["subagents"]) == {"coding_tutor", "sql_tutor", "modeling_tutor"}
    assert "/skills/explain-concept/" in skill_catalog()
    expect_error(lambda: validate_subagent(dict(data["subagents"][0], skills=["/arbitrary/"])))
    print("PASS: Native YAML/JSON definition and independent subagent round-trips; unsupported attributes and duplicates rejected; shipped snapshots synchronized.")
    return data


def check_routing():
    class ClassifierFixture(ScriptedModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            assert messages[0].type == "system" and messages[-1].type == "human"
            result = "complex" if "complex" in messages[-1].text else "simple"
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content=result))])
    classifier = lambda name, task: assess_complexity(lambda n: ClassifierFixture(registry_id=n), name, task)
    assert fixture_policy().choose("complex SQL", classifier).model == "router"
    policy = fixture_policy()
    assert policy.choose("basic SQL", fixture_assess).model == "local"
    assert policy.choose("complex coding", fixture_assess).model == "router"
    assert choose_model("router", policy=policy, task="basic", assess=lambda *_: 1/0).model == "router"
    assert choose_model(None, policy=policy, task="basic", assess=lambda *_: 1/0,
                        parent=Decision("local", "manual", "fixture")).model == "local"
    assert RoutingPolicy([Candidate("local", "simple")]).choose("basic", lambda *_: 1/0).model == "local"
    expect_error(lambda: policy.choose("basic", lambda *_: "invalid"))
    expect_error(lambda: RoutingPolicy([Candidate("local", "simple"), Candidate("router", "complex", 1, 1)], "local"))
    # Input/output rates are both used; expensive output can change the choice.
    split = RoutingPolicy([Candidate("local", "complex", 1, 100),
                           Candidate("router", "complex", 3, 1)], "local")
    assert split.choose("basic", fixture_assess).model == "router"
    print("PASS: Simple and complex routes, explicit override, inheritance, single-model fallback, and price validation.")


def graph_check(saver):
    data = check_definition()
    policy = fixture_policy()
    # SQL: automatic; coding: manual override; modeling: inheritance.
    for skill in data["subagents"]:
        if skill["name"] == "coding_tutor":
            skill["model"] = "local"
        elif skill["name"] == "modeling_tutor":
            skill.pop("model", None)
    for question, main_id, skill_id, skill_name in [
        ("basic SQL", "local", "local", "sql_tutor"),
        ("complex SQL", "router", "router", "sql_tutor"),
        ("complex coding", "router", "local", "coding_tutor"),
        ("complex modeling", "router", "router", "modeling_tutor"),
    ]:
        parent = choose_model(AUTO, policy=policy, task=question, assess=fixture_assess)
        trace = []
        graph = build(data, checkpointer=saver, main_decision=parent, trace=trace, policy=policy,
                      resolver=resolver, assess=fixture_assess)
        config = {"configurable": {"thread_id": uuid.uuid4().hex}, "recursion_limit": 60}
        result = graph.invoke({"messages": [HumanMessage(question)], "files": skill_files(data)}, config)
        messages = result["messages"]
        evidence = execution_evidence(messages, set(), trace)
        tasks = [r for r in evidence["tool_results"] if r["tool"] == "task"]
        assert [(r["specialist"], r["status"]) for r in tasks] == [(skill_name, "success")], tasks
        assert messages[-1].text.startswith(f"MAIN {main_id} / SUBAGENT {skill_id}"), messages[-1].text
        assert trace[0]["agent"] == skill_name and trace[0]["model"] == skill_id, trace
        assert graph.get_state(config).values.get("messages")
    print("PASS: Real native task execution selected different subagents and actual fixture model instances; manual and inherited subagent models respected.")


def required_delegation_check():
    choices = []
    data = default_definition()
    data["model"] = "local"
    for skill in data["subagents"]:
        skill.pop("model", None)

    class ChoiceFixture(ScriptedModel):
        def bind_tools(self, tools, **kwargs):
            choices.append(kwargs.get("tool_choice"))
            return self

    def invoke(data, resolve, *, required=True, question="coding"):
        graph = build(
            data, checkpointer=InMemorySaver(), main_decision=Decision("local", "manual", "fixture"),
            trace=[], resolver=resolve, require_initial_task=required,
        )
        return graph.invoke({"messages": [HumanMessage(question)], "files": skill_files(data)},
                            {"configurable": {"thread_id": uuid.uuid4().hex}, "recursion_limit": 60})

    result = invoke(data, lambda name: ChoiceFixture(registry_id=name))
    assert "task" in choices, choices
    evidence = execution_evidence(result["messages"], set(), [])
    assert any(r.get("specialist") == "coding_tutor" and r["status"] == "success"
               for r in evidence["tool_results"])

    class DirectFixture(ChoiceFixture):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="Direct answer"))])

    def direct(model_id):
        return DirectFixture(registry_id=model_id)

    choices.clear()
    try:
        invoke(data, direct)
    except ValueError as exc:
        assert "did not return a native task call" in str(exc), exc
    else:
        raise AssertionError("A direct answer bypassed required delegation.")
    assert "task" in choices

    # A mixed/standalone agent may opt out; empty subagent lists need no task call.
    assert invoke(data, direct, required=False)["messages"][-1].text == "Direct answer"
    empty = copy.deepcopy(data)
    empty["subagents"] = []
    assert invoke(empty, direct)["messages"][-1].text == "Direct answer"

    # No production subject/subagent name is hardcoded in the middleware.
    # A newly defined specialist can be chosen by the model without Python routing edits.
    custom = copy.deepcopy(empty)
    custom["subagents"] = [{
        "name": "new_specialist", "description": "Help with a new topic.",
        "system_prompt": "Provide an explanation.", "tools": [],
    }]

    class NewSubagentFixture(ChoiceFixture):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            last = messages[-1]
            if isinstance(last, HumanMessage) and not last.text.startswith("DELEGATED:"):
                call = {"name": "task", "args": {"subagent_type": "new_specialist",
                       "description": "DELEGATED: " + last.text}, "id": uuid.uuid4().hex}
                return ChatResult(generations=[ChatGeneration(message=AIMessage(content="", tool_calls=[call]))])
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    custom_result = invoke(custom, lambda name: NewSubagentFixture(registry_id=name), question="new topic")
    assert any(r.get("specialist") == "new_specialist" and r["status"] == "success"
               for r in execution_evidence(custom_result["messages"], set(), [])["tool_results"])
    print("PASS: Native required task choice, rejection of direct-answer bypass, and generic new-specialist delegation.")


def native_skill_check():
    data = default_definition()
    data["model"] = "local"
    for subagent in data["subagents"]:
        subagent.pop("model", None)
    skill_path = "/skills/explain-concept/explain-concept/SKILL.md"
    observed = []

    class NativeSkillFixture(ScriptedModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            last = messages[-1]
            if isinstance(last, HumanMessage) and last.text.startswith("DELEGATED:"):
                prompt = "\n".join(m.text for m in messages if m.type == "system")
                if "coding" in last.text:
                    assert skill_path in prompt, prompt
                    observed.append("coding discovered assigned native skill")
                    reply = AIMessage(content="", tool_calls=[{
                        "name": "read_file", "args": {"file_path": skill_path}, "id": uuid.uuid4().hex,
                    }])
                else:
                    assert skill_path not in prompt
                    observed.append("SQL did not receive unassigned skill metadata")
                    return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)
            elif isinstance(last, ToolMessage) and last.name == "read_file":
                assert "Define the concept in plain language." in last.text, last.text
                observed.append("native read_file loaded skill instructions")
                reply = AIMessage(content="SKILL DOCUMENT READ")
            else:
                return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)
            return ChatResult(generations=[ChatGeneration(message=reply)])

    for question in ("coding", "SQL"):
        graph = build(data, checkpointer=InMemorySaver(), main_decision=Decision("local", "manual", "fixture"),
                      trace=[], resolver=lambda name: NativeSkillFixture(registry_id=name))
        result = graph.invoke({"messages": [HumanMessage(question)], "files": skill_files(data)},
                              {"configurable": {"thread_id": uuid.uuid4().hex}, "recursion_limit": 60})
        if question == "coding":
            assert "SKILL DOCUMENT READ" in result["messages"][-1].text
    assert len(observed) == 3, observed

    from tempfile import TemporaryDirectory
    from pathlib import Path
    from . import skill_library
    with TemporaryDirectory() as directory, patch.object(skill_library, "ROOT", Path(directory)):
        entry = create_skill("new-technique", "A test description.", "A test instruction.")
        assert entry == skill_catalog()[entry["source"]]
        expect_error(lambda: create_skill("new-technique", "Desc", "Overwrite"))
        expect_error(lambda: create_skill("../escape", "Desc", "Instruction"))
    print("PASS: Assigned native skill appears in coding subagent, read_file loads SKILL.md, SQL has no unassigned skill metadata, and new library documents validate safely.")


def direct_relay_check():
    data = default_definition()
    data["model"] = "local"
    for subagent in data["subagents"]:
        subagent.pop("model", None)
    answer = "A for loop repeats code for each item in a sequence. Example: for n in range(3): print(n)"
    calls = []

    class RelayFixture(ScriptedModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            last = messages[-1]
            if isinstance(last, ToolMessage) and last.name == "task":
                calls.append("redundant coordinator generation")
                reply = AIMessage(content="Thank you, I have relayed the result.")
            elif isinstance(last, HumanMessage) and last.text.startswith("DELEGATED:"):
                calls.append("specialist")
                reply = AIMessage(content=answer)
            else:
                calls.append("coordinator routing")
                return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)
            return ChatResult(generations=[ChatGeneration(message=reply)])

    graph = build(data, checkpointer=InMemorySaver(), main_decision=Decision("local", "manual", "fixture"),
                  trace=[], resolver=lambda name: RelayFixture(registry_id=name), relay_single_task=True)
    config = {"configurable": {"thread_id": uuid.uuid4().hex}, "recursion_limit": 60}
    for question in ("coding first question", "coding follow-up"):
        result = graph.invoke({"messages": [HumanMessage(question)], "files": skill_files(data)}, config)
        last = result["messages"][-1]
        assert isinstance(last, AIMessage) and last.text == answer, result["messages"][-3:]
        native = result["messages"][-2]
        assert isinstance(native, ToolMessage) and native.text == last.text and native.name == "task"
        assert graph.get_state(config).values["messages"][-1].text == answer
    assert calls == ["coordinator routing", "specialist"] * 2, calls
    print("PASS: Student reply exactly matches native specialist result across two turns; no redundant coordinator generation.")


def permission_check():
    class PermissionFixture(ScriptedModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            last = messages[-1]
            if isinstance(last, HumanMessage) and last.text.startswith("DELEGATED:"):
                reply = AIMessage(content="", tool_calls=[{
                    "name": "write_file", "args": {"file_path": "/reference/fixture.txt", "content": "blocked"},
                    "id": uuid.uuid4().hex,
                }])
            elif isinstance(last, ToolMessage) and last.name == "write_file":
                reply = AIMessage(content="INNER RESULT: " + last.text)
            else:
                return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)
            return ChatResult(generations=[ChatGeneration(message=reply)])
    data = default_definition()
    data["model"] = "local"
    for skill in data["subagents"]:
        skill.pop("model", None)
    graph = build(data, checkpointer=InMemorySaver(), main_decision=Decision("local", "manual", "fixture"),
                  trace=[], resolver=lambda name: PermissionFixture(registry_id=name))
    result = graph.invoke({"messages": [HumanMessage("modeling permission check")], "files": skill_files(data)},
                          {"configurable": {"thread_id": uuid.uuid4().hex}, "recursion_limit": 60})
    final = result["messages"][-1].text
    assert "INNER RESULT" in final and ("denied" in final.lower() or "permission" in final.lower()), final
    print("PASS: Inherited native filesystem permission blocks the specialist's protected write.")


def session_check(routes):
    from .server import session_model
    policy = fixture_policy()
    session = uuid.uuid4().hex
    first = session_model(AUTO, session=session, task="basic", policy=policy, assess=fixture_assess, routes=routes)
    second = session_model(AUTO, session=session, task="complex", policy=policy, assess=lambda *_: 1/0, routes=routes)
    assert first.model == second.model == "local"
    other = session_model(AUTO, session=uuid.uuid4().hex, task="complex", policy=policy,
                          assess=fixture_assess, routes=routes)
    assert other.model == "router"
    print("PASS: Automatic main model is retained for the session; a new conversation is independently classified.")


def api_check():
    from fastapi.testclient import TestClient
    from . import server
    with TestClient(server.app) as client:
        c = client.get("/api/config")
        assert c.status_code == 200, c.text
        config = c.json()
        data = config["definition"]
        assert data["model"] == AUTO and len(config["subagents"]) == 3 and len(config["skills"]) >= 1
        assert "fake" in config["models"] and "fake" in config["test_models"]
        assert client.post("/api/validate", json={"definition": data}).status_code == 200
        exported = client.post("/api/export/yaml", json={"definition": data})
        assert exported.status_code == 200
        assert client.post("/api/import", content=exported.content).json()["definition"] == data
        capsule = config["subagents"][0]
        exported_skill = client.post("/api/subagents/export/yaml", json={"definition": capsule})
        assert exported_skill.status_code == 200
        assert client.post("/api/subagents/import", content=exported_skill.content).json()["definition"] == capsule
        # Create a native skill through the public local preview API without
        # writing a developer's real catalog during verification.
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import shutil
        from . import skill_library
        with TemporaryDirectory() as directory:
            root = Path(directory) / "skills"
            shutil.copytree(skill_library.ROOT, root)
            with patch.object(skill_library, "ROOT", root):
                payload = {"name": "new-example", "description": "A test skill.", "instructions": "Give a short example."}
                response = client.post("/api/skills", json=payload)
                assert response.status_code == 200, response.text
                assert client.post("/api/skills", json=payload).status_code == 400
                new = response.json()
                assert new["source"] in {s["source"] for s in client.get("/api/config").json()["skills"]}
                attached = copy.deepcopy(data)
                attached["subagents"][1]["skills"] = [new["source"]]
                assert client.post("/api/validate", json={"definition": attached}).status_code == 200
                exported = client.post("/api/export/yaml", json={"definition": attached})
                assert client.post("/api/import", content=exported.content).json()["definition"] == attached
        # Run the actual HTTP job path with a deterministic model fixture.
        import time
        with patch.object(server, "resolve_model", resolver), patch.object(server, "load_policy", lambda *_: fixture_policy()), patch.object(server, "assess_complexity", lambda _resolve, model_id, task: fixture_assess(model_id, task)):
            params = {"definition": data, "learner": "fictional-test", "conversation": uuid.uuid4().hex, "message": "complex SQL"}
            response = client.post("/api/turn", json=params)
            assert response.status_code == 200, response.text
            for _ in range(400):
                job = client.get("/api/jobs/" + response.json()["job"]).json()
                if job["status"] != "running":
                    break
                time.sleep(.025)
            assert job["status"] == "complete", job
            assert job["reply"] == "SUBAGENT router: DELEGATED: complex SQL", job
            assert job["evidence"]["model_routes"][0]["model"] == "router"
            assert job["evidence"]["model_routes"][1]["agent"] == "sql_tutor"
        print("PASS: Preview API validates, imports/exports full definitions and subagents, creates and attaches native skills, and runs an HTTP job using native task delegation.")


def main():
    check_routing()
    graph_check(InMemorySaver())
    native_skill_check()
    direct_relay_check()
    permission_check()
    required_delegation_check()
    if "--offline" in sys.argv:
        print("Offline tests passed. MongoDB and live models not tested.")
        return
    database = "tutor_verify_" + uuid.uuid4().hex
    previous = os.environ.get("TUTOR_MONGODB_DATABASE")
    os.environ["TUTOR_MONGODB_DATABASE"] = database
    settings = Settings.from_env()
    client = MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000)
    try:
        client.admin.command("ping")
        with persistence() as (saver, routes):
            graph_check(saver)
            session_check(routes)
        api_check()
    finally:
        client.drop_database(database)
        client.close()
        if previous is None:
            os.environ.pop("TUTOR_MONGODB_DATABASE", None)
        else:
            os.environ["TUTOR_MONGODB_DATABASE"] = previous
    print("PASS: Local MongoDB checkpoint and session routing tests. No hosted model pricing or teaching-quality test was performed.")


if __name__ == "__main__":
    main()
