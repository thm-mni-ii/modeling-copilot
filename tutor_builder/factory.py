"""Resolve a portable, native-shaped agent definition using THM's registries."""
import copy
import hashlib
import inspect
import os
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

import yaml
from deepagents import create_deep_agent
from deepagents.backends import StateBackend
from deepagents.middleware.filesystem import FilesystemPermission
from langchain.agents.middleware import AgentMiddleware, ModelCallLimitMiddleware, hook_config
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.mongodb import MongoDBSaver
from pymongo import MongoClient

from modeling_agents.models import create_chat_model, load_model_specs
from modeling_agents.settings import Settings
from modeling_agents.tools import resolve_tools

from .routing import AUTO, assess_complexity, choose_model, load_policy
from .skill_library import catalog as skill_catalog, selected_documents

HOME = Path(__file__).resolve().parent
FIELDS = {"name", "model", "system_prompt", "tools", "subagents", "permissions"}
SUBFIELDS = {"name", "description", "model", "system_prompt", "tools", "permissions", "skills"}


def _validate_spec(spec, *, subagent, models):
    if not isinstance(spec, dict):
        raise ValueError("Definition must be an object.")
    fields = SUBFIELDS if subagent else FIELDS
    extra = set(spec) - fields
    if extra:
        raise ValueError("Unsupported fields: " + ", ".join(sorted(map(str, extra))) + ". Use native system_prompt for instructions.")
    required = ("name", "description", "system_prompt") if subagent else ("name", "model", "system_prompt")
    for key in required:
        if not isinstance(spec.get(key), str) or not spec[key].strip():
            raise ValueError(f"{key} must be a non-empty string.")
    if "model" in spec and (not isinstance(spec["model"], str) or spec["model"] not in {*models, AUTO}):
        raise ValueError("Model must be automatic or a THM registry ID; omit it on a subagent to inherit.")
    if subagent and (spec["name"] == "general-purpose" or not all(c.isalnum() or c in "_-" for c in spec["name"])):
        raise ValueError("Subagent names must use letters, numbers, hyphens or underscores; general-purpose is reserved.")
    if subagent:
        sources = spec.get("skills", [])
        if not isinstance(sources, list) or not all(isinstance(path, str) for path in sources):
            raise ValueError("skills must list native skill source paths.")
        available_sources = skill_catalog() if sources else {}
        if len(set(sources)) != len(sources) or any(path not in available_sources for path in sources):
            raise ValueError("Skills must be unique, available sources from the skill library.")
    tools = spec.get("tools", [])
    if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
        raise ValueError("tools must list registered tool names.")
    resolve_tools(tools)
    rules = spec.get("permissions", [])
    if not isinstance(rules, list):
        raise ValueError("permissions must be a list.")
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != {"operations", "paths", "mode"}:
            raise ValueError("Permissions use native operations, paths and mode.")
        if rule["mode"] not in ("allow", "deny"):
            raise ValueError("This preview accepts allow/deny filesystem permissions.")
        if not isinstance(rule["operations"], list) or not rule["operations"] or any(op not in ("read", "write") for op in rule["operations"]):
            raise ValueError("Permission operations must list read and/or write.")
        if not isinstance(rule["paths"], list) or not rule["paths"] or not all(isinstance(p, str) and p.startswith("/") and ".." not in p.split("/") for p in rule["paths"]):
            raise ValueError("Permission paths must be absolute virtual paths.")
        FilesystemPermission(**rule)


def validate_subagent(raw):
    data = copy.deepcopy(raw)
    _validate_spec(data, subagent=True, models=load_model_specs())
    return data


def validate(raw):
    data = copy.deepcopy(raw)
    models = load_model_specs()
    _validate_spec(data, subagent=False, models=models)
    if set(data) - set(inspect.signature(create_deep_agent).parameters):
        raise ValueError("Installed Deep Agents version does not support this definition.")
    if not isinstance(data.get("subagents", []), list):
        raise ValueError("subagents must be a list of native subagent declarations.")
    for spec in data.get("subagents", []):
        _validate_spec(spec, subagent=True, models=models)
    names = [s["name"] for s in data.get("subagents", [])]
    if len(set(names)) != len(names):
        raise ValueError("Subagent names must be distinct.")
    return data


def dumps(data):
    return yaml.safe_dump(validate(data), allow_unicode=True, sort_keys=False)


def dump_subagent(data):
    return yaml.safe_dump(validate_subagent(data), allow_unicode=True, sort_keys=False)


def subagent_catalog():
    result = {}
    for path in sorted((HOME / "subagents").glob("*.yaml")):
        data = validate_subagent(yaml.safe_load(path.read_text(encoding="utf-8-sig")))
        if data["name"] in result:
            raise ValueError(f"Duplicate subagent name in catalog: {data['name']}")
        result[data["name"]] = data
    return result


def default_definition():
    return validate(yaml.safe_load((HOME / "modeling-tutor.yaml").read_text(encoding="utf-8-sig")))


@contextmanager
def persistence():
    settings = Settings.from_env()
    client = MongoClient(settings.mongodb_uri, tz_aware=True, serverSelectionTimeoutMS=5000)
    try:
        client.admin.command("ping")
        database = os.environ.get("TUTOR_MONGODB_DATABASE", "agents_architecture_preview")
        if database in ("admin", "config", "local", settings.agents_database):
            raise ValueError("Preview requires its own MongoDB database name.")
        yield MongoDBSaver(client, db_name=database), client[database]["session_model_routes"]
    finally:
        client.close()


def resolve_model(model_id):
    return create_chat_model(model_id)[0]


class RequireInitialTaskMiddleware(AgentMiddleware):
    """For the delegation-only tutor, require a declared subagent on the first call.

    The model still selects the subagent using the system prompt and descriptions.
    No subject-specific routing rules are imposed by Python.
    """
    def __init__(self, names):
        self.names = frozenset(names)

    def wrap_model_call(self, request, handler):
        # A tool result is followed by ordinary native agent execution.
        if not request.messages or not isinstance(request.messages[-1], HumanMessage):
            return handler(request)
        task_tools = [tool for tool in request.tools if getattr(tool, "name", None) == "task"]
        if not task_tools:
            raise ValueError("The native task tool is not available for this model.")
        response = handler(request.override(tools=task_tools, tool_choice="task"))
        calls = [
            call for message in response.result if isinstance(message, AIMessage)
            for call in message.tool_calls
        ]
        if not calls or any(
            call["name"] != "task" or call["args"].get("subagent_type") not in self.names
            for call in calls
        ):
            raise ValueError(
                "The model did not return a native task call for a declared subagent. "
                "Select a model that supports required tool selection."
            )
        return response


class RelaySingleTaskResult(AgentMiddleware):
    """For the one-specialist preview, relay its native result without another LLM call.

    Multiple-task coordination remains normal Deep Agents execution. This hook does
    not select a specialist, invoke one itself, or manufacture a tool result.
    """
    def __init__(self, names):
        self.names = frozenset(names)

    @hook_config(can_jump_to=["end"])
    def before_model(self, state, runtime):
        messages = state["messages"]
        # Match only the just-executed task, never an old result from session history.
        if len(messages) < 2:
            return None
        call_message, result = messages[-2:]
        if not isinstance(call_message, AIMessage) or not isinstance(result, ToolMessage):
            return None
        if len(call_message.tool_calls) != 1:
            return None
        call = call_message.tool_calls[0]
        if (call["name"] != "task" or call["id"] != result.tool_call_id
                or call["args"].get("subagent_type") not in self.names
                or result.status != "success"):
            return None
        if not result.text.strip():
            raise ValueError("The selected subagent returned no answer.")
        # Persist the exact student-facing text in the native graph's conversation.
        return {"messages": [AIMessage(content=result.text)], "jump_to": "end"}


class SubagentModelMiddleware(AgentMiddleware):
    """Native LangChain model-call middleware on a native Deep Agents subagent."""
    def __init__(self, name, selection, parent, policy, assess, resolve, trace, initial_model):
        self.subagent_name = name
        self.selection = selection
        self.parent = parent
        self.policy = policy
        self.assess = assess
        self.resolve = resolve
        self.trace = trace
        self.initial_model = initial_model
        self.initial_id = parent.model if selection in (None, AUTO) else selection
        self.decisions = {}
        self.lock = Lock()

    def wrap_model_call(self, request, handler):
        # The isolated subagent receives the actual delegated task as a HumanMessage.
        task = next((msg.text for msg in reversed(request.messages) if isinstance(msg, HumanMessage)), "")
        key = hashlib.sha256(task.encode()).hexdigest()
        with self.lock:
            if key not in self.decisions:
                choice = choose_model(self.selection, policy=self.policy, task=task, assess=self.assess, parent=self.parent)
                model = self.initial_model if choice.model == self.initial_id else self.resolve(choice.model)
                self.decisions[key] = (choice, model)
                self.trace.append({"agent": self.subagent_name, **choice.as_dict()})
            choice, model = self.decisions[key]
        return handler(request.override(model=model))


def build(raw, *, checkpointer, main_decision, trace, policy=None, resolver=resolve_model, assess=None,
          main_call_limit=12, subagent_call_limit=4, require_initial_task=True,
          relay_single_task=False):
    data = validate(raw)
    kwargs = copy.deepcopy(data)
    if data["model"] != AUTO and data["model"] != main_decision.model:
        raise ValueError("Manual main model does not match the resolved model.")
    if policy is None and (data["model"] == AUTO or any(s.get("model") == AUTO for s in data.get("subagents", []))):
        policy = load_policy(load_model_specs())
    if assess is None:
        assess = lambda model_id, task: assess_complexity(resolver, model_id, task)
    main_model = resolver(main_decision.model)
    kwargs["model"] = main_model
    kwargs["tools"] = resolve_tools(kwargs.get("tools", []))
    kwargs["permissions"] = [FilesystemPermission(**rule) for rule in kwargs.get("permissions", [])]
    for spec in kwargs.get("subagents", []):
        selection = spec.get("model")
        # Use the selected main model as the initial automatic subagent model; the
        # middleware replaces it before a model call using the delegated task.
        spec["model"] = main_model if selection in (None, AUTO) else resolver(selection)
        if "tools" in spec:
            spec["tools"] = resolve_tools(spec["tools"])
        if "permissions" in spec:
            spec["permissions"] = [FilesystemPermission(**rule) for rule in spec["permissions"]]
        spec["middleware"] = [
            SubagentModelMiddleware(spec["name"], selection, main_decision, policy, assess, resolver, trace, spec["model"]),
            ModelCallLimitMiddleware(run_limit=subagent_call_limit),
        ]
    names = [spec["name"] for spec in data.get("subagents", [])]
    middleware = []
    if relay_single_task and names:
        middleware.append(RelaySingleTaskResult(names))
    middleware.append(ModelCallLimitMiddleware(run_limit=main_call_limit))
    if require_initial_task and names:
        middleware.append(RequireInitialTaskMiddleware(names))
    kwargs.update(checkpointer=checkpointer, backend=StateBackend(), middleware=middleware)
    return create_deep_agent(**kwargs)


def thread_id(owner, definition, conversation, documents=None):
    documents = selected_documents(definition) if documents is None else documents
    skill_version = hashlib.sha256("".join(entry["document"] for entry in documents.values()).encode()).hexdigest()
    return "tutor-" + hashlib.sha256((owner + "\0" + dumps(definition) + "\0" + conversation + "\0" + skill_version).encode()).hexdigest()
