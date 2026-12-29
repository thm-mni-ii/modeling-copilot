"""Report actual native tool results and observed model selection separately."""
from langchain_core.messages import AIMessage, ToolMessage


def execution_evidence(messages, previous_ids, model_routes):
    fresh = [m for m in messages if m.id not in previous_ids]
    calls = {}
    for message in fresh:
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                calls[call["id"]] = call
    results = []
    for message in fresh:
        if isinstance(message, ToolMessage):
            call = calls.get(message.tool_call_id, {})
            entry = {"tool": message.name or call.get("name", "unknown"), "status": getattr(message, "status", "success")}
            if entry["tool"] == "task":
                entry["specialist"] = call.get("args", {}).get("subagent_type", "unknown")
            results.append(entry)
    return {"tool_results": results, "model_routes": list(model_routes)}
