import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_CONTEXT_CHARS = 200_000


class RunContext(BaseModel):
    """What the client sees while it sends a message. Tools read it; the model only gets what a tool returns.

    The browser sends it with every message, so it shows unsaved editor changes. It holds only the user's own view and
    is untrusted data: never use it for permission decisions.
    """

    model_config = ConfigDict(extra="forbid")

    task: str = Field(default="", max_length=50_000)
    diagram: dict[str, Any] | None = None

    @field_validator("diagram")
    @classmethod
    def limit_size(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is not None and len(json.dumps(value)) > MAX_CONTEXT_CHARS:
            raise ValueError("The diagram is too large")
        return value
