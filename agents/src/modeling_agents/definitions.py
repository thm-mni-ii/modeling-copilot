import hashlib
import json

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .settings import Settings


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_model_calls: int = Field(ge=1)


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    version: int
    description: str
    model: str
    instructions: str
    tools: list[str]
    limits: Limits


def load_definition(definition_id: str) -> Definition:
    path = Settings.from_env().definitions_dir / f"{definition_id}.yaml"
    if not path.is_file():
        raise ValueError(f"Unknown definition '{definition_id}' ({path})")
    definition = Definition(**yaml.safe_load(path.read_text(encoding="utf-8")))
    if definition.id != definition_id:
        raise ValueError(f"Definition file '{path.name}' has mismatching id '{definition.id}'")
    return definition


def definition_hash(definition: Definition) -> str:
    payload = json.dumps(definition.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
