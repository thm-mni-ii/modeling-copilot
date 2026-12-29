"""Laptop-only model compatibility settings; not part of the shared graph factory."""
from deepagents import HarnessProfile, register_harness_profile

from modeling_agents.models import create_chat_model


def resolve_model(model_id):
    model, spec = create_chat_model(model_id)
    if model_id == "local" and spec.model == "tutor-preview:4b-16k":
        register_harness_profile(
            "openai:tutor-preview:4b-16k",
            HarnessProfile(excluded_tools=frozenset({"ls", "glob", "grep", "write_file", "delete", "execute"})),
        )
        model = model.model_copy(update={
            "max_tokens": 512, "stream_chunk_timeout": 600.0,
            "profile": {**(model.profile or {}), "max_input_tokens": 16384, "max_output_tokens": 512},
        })
    return model
