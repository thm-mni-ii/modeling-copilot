"""Portable, strict agent capabilities. Secrets and implementations remain server-side."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class SubagentDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    role: Literal["advisor", "reviewer"] = "advisor"
    model: str
    instructions: str = Field(min_length=1, max_length=10000)
    tools: list[str] = Field(default_factory=list, max_length=10)
    max_model_calls: int = Field(default=2, ge=1, le=4)

class MemoryPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    namespace: str = Field(default="modeling", pattern=r"^[a-z][a-z0-9_-]{0,39}$")
    retention_days: int = Field(default=90, ge=1, le=365)
    max_records: int = Field(default=12, ge=1, le=50)
    # The model can propose a note; only an educator approval permits a write.
    approval_required: Literal[True] = True

class AgentPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    autonomy: Literal["guided", "supervised"] = "guided"
    approval_required: list[str] = Field(default_factory=list, max_length=30)
    max_reply_words: int = Field(default=90, ge=30, le=200)
    max_specialist_calls: int = Field(default=2, ge=0, le=4)

    @model_validator(mode="after")
    def unique(self):
        if len(set(self.approval_required)) != len(self.approval_required):
            raise ValueError("Duplicate approval rules are not allowed.")
        return self
