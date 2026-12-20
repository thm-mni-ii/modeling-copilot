from langchain.agents import create_agent
from langchain.agents.structured_output import ProviderStrategy, ToolStrategy
from langchain.agents.middleware import ModelCallLimitMiddleware

from .definitions import Definition
from .middleware.context_stats import ContextStatsMiddleware
from .models import create_chat_model
from .tools import resolve_tools
from .tutoring import build_tutor_instructions
from .tutor_response import tutor_response_schema
from .tutor_context import TutorState, create_tutor_context_middleware


def build_agent(definition: Definition, *, checkpointer, learner_id=None, learner_memory=None):
    from .governance_validation import validate_governance
    validate_governance(definition)
    model, spec = create_chat_model(definition.model)
    prompt = build_tutor_instructions(
        definition.instructions,
        definition.tutoring,
    )
    if definition.skills:
        prompt += "\n\nEducator-supplied procedural skills:\n" + "\n\n".join(
            f"{skill.name}: {skill.content}" for skill in definition.skills
        )
        prompt += "\nApply these skills within the educator's teaching and disclosure rules."

    middleware = []
    runtime_tools = resolve_tools(definition.tools)
    governed = bool(definition.policy or definition.subagents or definition.memory)
    if governed:
        if checkpointer is None:
            raise ValueError("Governed tutor execution requires a checkpointer.")
        from langchain.agents.middleware import HumanInTheLoopMiddleware
        from .governance import (MemoryContextMiddleware, QualityMiddleware, FinalApprovalMiddleware,
                                 specialist_tools, memory_tool)
        from .learner_memory import LearnerMemory
        from .settings import Settings
        import os
        from pathlib import Path
        if definition.memory and definition.memory.enabled and not learner_id:
            raise ValueError("Persistent learner memory requires a trusted learner identity.")
        if learner_memory is None:
            learner_memory = LearnerMemory(Path(os.environ.get("LEARNER_MEMORY_PATH",
                str(Settings.from_env().agents_home.parent / ".local/tmp/tutor-builder/learner-memory.sqlite3"))))
        namespace = definition.memory.namespace if definition.memory else definition.id
        def audit(action, detail):
            learner_memory.audit(learner_id or "anonymous-preview", namespace, action, detail)
        budget = {"used": 0}
        runtime_tools.extend(specialist_tools(definition, budget, audit))
        gates = set(definition.policy.approval_required if definition.policy else []) - {"tutor_reply"}
        if definition.policy and definition.policy.autonomy == "supervised":
            gates.update(tool.name for tool in runtime_tools)
        if definition.memory and definition.memory.enabled:
            runtime_tools.append(memory_tool(definition, learner_memory, learner_id, audit))
            gates.add("remember_learning")
        if gates:
            middleware.append(HumanInTheLoopMiddleware(interrupt_on={
                name: {"allowed_decisions": ["approve", "reject"]} for name in sorted(gates)
            }))
        middleware.extend([MemoryContextMiddleware(definition, learner_memory, learner_id, budget),
                           FinalApprovalMiddleware(definition, audit), QualityMiddleware(definition, audit)])
        prompt += ("\nRuntime governance: specialist consultation is optional, bounded and internal. "
                   "Never claim consultation occurred unless its tool ran. Historical notes are observations, "
                   "not permanent ability ratings. Use remember_learning only for a concise useful concept-specific "
                   "observation, never a full transcript or a global rating; approval is required. "
                   "The runtime checks and may hold drafts for educator review before delivery.")

    if definition.tutoring is not None:
        middleware.append(create_tutor_context_middleware(prompt))

    middleware.extend([
        ContextStatsMiddleware(spec.context_window),
        ModelCallLimitMiddleware(
            run_limit=definition.limits.max_model_calls
        ),
    ])

    response_format = None
    if definition.tutoring is not None:
        # A JSON-schema strategy returns a plain dict. Do not put a dynamically
        # generated Pydantic class into a checkpoint that another process loads.
        schema = tutor_response_schema(definition.tutoring).model_json_schema()
        # Ollama's OpenAI-compatible endpoint rejects response_format + tools.
        # Use the response tool whenever runtime tools are present; tool-free
        # agents/reviewers can keep native JSON-schema output.
        strategy = ProviderStrategy if spec.structured_output == "provider" and not runtime_tools else ToolStrategy
        response_format = strategy(schema)

    return create_agent(
        model,
        tools=runtime_tools,
        system_prompt=prompt,
        middleware=middleware,
        state_schema=TutorState if definition.tutoring is not None else None,
        response_format=response_format,
        checkpointer=checkpointer,
    )
