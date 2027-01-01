"""What still keeps a definition from running, before anything is built."""

from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from .definitions import DeepOptions, Definition, Loop, Use, targets
from .flow import READABLE
from .registry import Registry

Issue = dict[str, str]


def issues(definition: Definition, *, tools: Registry, middleware: Registry, models: dict[str, bool]) -> list[Issue]:
    """`models` maps each known model id to its availability.

    Entries are `{code, where, detail}`; `where` is `general`, `subagent:<name>`, `skill:<name>`, `state:<name>` or
    `node:<id>`.
    """
    found: list[Issue] = []

    def add(code: str, where: str = "general", detail: str = "") -> None:
        found.append({"code": code, "where": where, "detail": detail})

    def check_model(model: str | None, where: str) -> None:
        if model is not None and model not in models:
            add("unknown_model", where, model)
        elif model is not None and not models[model]:
            add("unavailable_model", where, model)

    def check_unique(names: list[str], code: str, where: str = "general") -> None:
        for name in sorted({n for n in names if names.count(n) > 1}):
            add(code, where, name)

    def check_uses(uses: list[Use], registry: Registry, code: str, where: str) -> None:
        for use in uses:
            if use.name not in registry:
                add(code, where, use.name)
                continue
            for error in registry[use.name].config_errors(use.config):
                add("invalid_config", where, f"{registry[use.name].title}: {error}")

    def check_loop(loop: Loop, where: str) -> None:
        if not loop.instructions.strip():
            add("missing_instructions", where)
        check_uses(loop.tools, tools, "unknown_tool", where)
        check_unique([use.name for use in loop.tools], "duplicate_tool", where)
        check_uses(loop.middleware, middleware, "unknown_middleware", where)
        single = [use.name for use in loop.middleware if use.name in middleware and not middleware[use.name].multiple]
        check_unique(single, "duplicate_middleware", where)
        if loop.response_format:
            schema = loop.response_format.json_schema
            try:
                Draft202012Validator.check_schema(schema)
            except SchemaError as error:
                add("invalid_schema", where, error.message)
            else:
                if schema.get("type") != "object" or not schema.get("properties"):
                    add("empty_schema", where)

    def check_deep(options: DeepOptions, where: str) -> None:
        if options.remember and options.file_tools is not None and not {"write_file", "edit_file"} <= set(options.file_tools):
            add("notes_need_tools", where)

    def check_names(names: list[str], known: set[str], code: str, where: str) -> None:
        for name in names:
            if name not in known:
                add(code, where, name)

    if not definition.title:
        add("missing_title")
    if not definition.model:
        add("missing_model")
    else:
        check_model(definition.model, "general")

    skills = {s.name for s in definition.skills}
    check_unique([s.name for s in definition.skills], "duplicate_skill")
    for skill in definition.skills:
        where = f"skill:{skill.name}"
        if not skill.description.strip():
            add("missing_description", where)
        if not skill.content.strip():
            add("missing_content", where)

    check_unique([s.name for s in definition.subagents], "duplicate_subagent")
    for subagent in definition.subagents:
        where = f"subagent:{subagent.name}"
        if not subagent.description.strip():
            add("missing_description", where)
        check_model(subagent.model, where)
        check_loop(subagent, where)
        check_names(subagent.skills, skills, "unknown_skill", where)

    if definition.kind != "flow":
        check_loop(definition, "general")
        if definition.kind == "deep_agent":
            check_deep(definition.deep, "general")
        return found

    flow = definition.flow
    fields = {f.name for f in flow.state}
    check_unique([f.name for f in flow.state], "duplicate_field")
    for name in sorted(fields & (READABLE | {"messages", "visits"})):
        add("reserved_field", f"state:{name}", name)

    ids = {n.id for n in flow.nodes}
    check_unique([n.id for n in flow.nodes], "duplicate_node")
    if flow.entry not in ids:
        add("missing_entry")

    def check_paths(paths: list[str | None], where: str) -> None:
        check_names([p for p in paths if p and p.split(".")[0] not in fields | READABLE], set(), "unknown_field", where)

    for node in flow.nodes:
        where = f"node:{node.id}"
        check_names([t for t in targets(node) if t], ids, "unknown_target", where)
        if node.type != "router" and node.writes and node.writes not in fields:
            add("unknown_field", where, node.writes)
        if node.type == "input":
            if not node.question.strip():
                add("missing_question", where)
        elif node.type == "tool":
            if not node.tool:
                add("missing_tool", where)
                continue
            check_uses([node.tool], tools, "unknown_tool", where)
            check_paths([a.field for a in node.arguments.values()], where)
            schema: dict[str, Any] = (tools[node.tool.name].input_schema or {}) if node.tool.name in tools else {}
            check_names(list(schema.get("required", [])), set(node.arguments), "missing_argument", where)
            if node.tool.name in tools:
                check_names(list(node.arguments), set(schema.get("properties", {})), "unknown_argument", where)
        elif node.type == "router":
            check_paths(node.reads, where)
            if not node.branches:
                add("missing_branches", where)
            check_unique([b.name for b in node.branches], "duplicate_branch", where)
            if node.decide_by == "model":
                check_model(node.model, where)
                if not node.instructions.strip():
                    add("missing_instructions", where)
                continue
            for branch in node.branches:
                if not branch.condition:
                    add("missing_condition", where, branch.name)
                else:
                    check_paths([branch.condition.field], where)
        else:
            check_model(node.model, where)
            check_loop(node, where)
            if node.harness == "deep_agent":
                check_deep(node.deep, where)
            check_paths(node.reads, where)
            check_names(node.subagents, {s.name for s in definition.subagents}, "unknown_subagent", where)
            check_names(node.skills, skills, "unknown_skill", where)
            if node.response_format and not node.writes:
                add("structured_without_field", where)

    if flow.entry in ids:
        by_id = {n.id: n for n in flow.nodes}
        reached, queue = set(), [flow.entry]
        while queue:
            current = queue.pop()
            if current in by_id and current not in reached:
                reached.add(current)
                queue.extend(t for t in targets(by_id[current]) if t)
        for node_id in sorted(ids - reached):
            add("unreachable_node", f"node:{node_id}")
    return found
