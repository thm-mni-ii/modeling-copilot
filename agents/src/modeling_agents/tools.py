from datetime import datetime, timezone

from langchain_core.tools import BaseTool, tool


@tool
def get_current_time() -> str:
    """Return the current UTC time as an ISO 8601 timestamp."""
    return datetime.now(timezone.utc).isoformat()


TOOLS: dict[str, BaseTool] = {get_current_time.name: get_current_time}


def resolve_tools(names: list[str]) -> list[BaseTool]:
    unknown = [n for n in names if n not in TOOLS]
    if unknown:
        raise ValueError(f"Unknown tool(s): {', '.join(unknown)}. Available: {', '.join(sorted(TOOLS))}")
    return [TOOLS[n] for n in names]
