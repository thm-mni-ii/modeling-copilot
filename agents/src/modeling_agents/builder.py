from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware

from .definitions import Definition
from .middleware.context_stats import ContextStatsMiddleware
from .models import create_chat_model
from .tools import resolve_tools


def build_agent(definition: Definition, *, checkpointer):
    model, spec = create_chat_model(definition.model)
    return create_agent(
        model,
        tools=resolve_tools(definition.tools),
        system_prompt=definition.instructions,
        middleware=[
            ContextStatsMiddleware(spec.context_window),
            ModelCallLimitMiddleware(run_limit=definition.limits.max_model_calls),
        ],
        checkpointer=checkpointer,
    )
