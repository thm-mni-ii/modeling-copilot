import os
from contextlib import nullcontext
from typing import Any

from openinference.instrumentation import using_user
from openinference.instrumentation.langchain import LangChainInstrumentor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


def setup_tracing() -> list[Any]:
    """Enable the configured tracing backends and return the LangChain callbacks a run needs.

    Phoenix: PHOENIX_COLLECTOR_ENDPOINT. Langfuse: LANGFUSE_BASE_URL plus LANGFUSE_PUBLIC_KEY/LANGFUSE_SECRET_KEY,
    read by the Langfuse SDK itself. Neither set: no tracing, no callbacks.
    """
    endpoint = os.environ.get("PHOENIX_COLLECTOR_ENDPOINT")
    if endpoint:
        provider = TracerProvider(resource=Resource.create({"service.name": "modeling-agents", "openinference.project.name": "modeling-agents"}))
        # Batch export runs in a background thread, so an unreachable backend never blocks or fails a run.
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint.rstrip("/") + "/v1/traces")))
        LangChainInstrumentor().instrument(tracer_provider=provider)
    if not os.environ.get("LANGFUSE_BASE_URL"):
        return []
    # Imported only when configured: the SDK sets up its own exporter on first use.
    from langfuse.langchain import CallbackHandler

    return [CallbackHandler()]


def user_context(owner_id: str | None):
    """Tag spans with the pseudonymous owner id (no-op without owner or when tracing is off)."""
    return using_user(owner_id) if owner_id else nullcontext()


def run_config(config: dict[str, Any], callbacks: list[Any], session_id: str, owner_id: str | None) -> dict[str, Any]:
    """Add tracing callbacks and the Langfuse session/user keys to a run config; unchanged without callbacks."""
    if not callbacks:
        return config
    metadata = {"langfuse_session_id": session_id, **({"langfuse_user_id": owner_id} if owner_id else {})}
    return {**config, "callbacks": callbacks, "metadata": metadata}
