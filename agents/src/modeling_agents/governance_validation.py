from .models import load_model_specs
from .tools import TOOLS

def validate_governance(definition):
    models=load_model_specs()
    names=[s.name for s in definition.subagents]
    if len(set(names)) != len(names):
        raise ValueError("Subagent names must be unique.")
    if sum(s.role == "reviewer" for s in definition.subagents)>1:
        raise ValueError("Use at most one automatic reviewer.")
    if (definition.subagents or definition.policy or definition.memory) and definition.tutoring is None:
        raise ValueError("Governance extensions currently require a tutor definition.")
    for sub in definition.subagents:
        if sub.role == "reviewer" and sub.tools:
            raise ValueError("The automatic reviewer is intentionally tool-free.")
        if sub.model not in models or not set(sub.tools).issubset(TOOLS):
            raise ValueError("Subagents must reference registered models and tools.")
        # Specialists cannot write externally. Future registry tools need explicit classification.
        if set(sub.tools) - {"get_current_time"}:
            raise ValueError("Specialist tools must be classified as read-only before enabling them.")
    actions=set(definition.tools)|{"tutor_reply"}|{"consult_"+s.name for s in definition.subagents if s.role=="advisor"}
    if definition.memory and definition.memory.enabled:
        actions.add("remember_learning")
    if definition.policy and not set(definition.policy.approval_required).issubset(actions):
        raise ValueError("Approval rules reference an unavailable action.")
    return definition
