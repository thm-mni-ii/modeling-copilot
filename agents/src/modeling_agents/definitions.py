import hashlib
import json

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .settings import Settings
from .tutoring import TutoringConfig
from .governance_config import AgentPolicy, MemoryPolicy, SubagentDefinition


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_model_calls: int = Field(ge=1)


class SkillDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)
    content: str = Field(min_length=1, max_length=10000)


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    version: int
    description: str
    model: str
    instructions: str
    tools: list[str]
    limits: Limits
    tutoring: TutoringConfig | None = None
    skills: list[SkillDefinition] = Field(default_factory=list, max_length=20)
    subagents: list[SubagentDefinition] = Field(default_factory=list, max_length=4)
    memory: MemoryPolicy | None = None
    policy: AgentPolicy | None = None


def load_definition(definition_id: str) -> Definition:
    path = Settings.from_env().definitions_dir / f"{definition_id}.yaml"
    if not path.is_file():
        raise ValueError(f"Unknown definition '{definition_id}' ({path})")
    definition = Definition(**yaml.safe_load(path.read_text(encoding="utf-8")))
    if definition.id != definition_id:
        raise ValueError(f"Definition file '{path.name}' has mismatching id '{definition.id}'")
    return definition


def definition_document(definition: Definition) -> dict:
    data = definition.model_dump(mode="json", exclude_none=True)
    if not data.get("skills"):
        data.pop("skills", None)
    if not data.get("subagents"):
        data.pop("subagents", None)
    return data


def definition_hash(definition: Definition) -> str:
    # Optional extensions must not change the hash of older definitions.
    payload = json.dumps(definition_document(definition), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
