import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    agents_home: Path
    mongodb_uri: str
    agents_database: str

    @property
    def models_path(self) -> Path:
        return self.agents_home / "config" / "models.yaml"

    @property
    def definitions_dir(self) -> Path:
        return self.agents_home / "definitions"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            agents_home=Path(os.environ.get("AGENTS_HOME") or Path(__file__).resolve().parents[2]),
            mongodb_uri=os.environ.get("MONGODB_URI", "mongodb://localhost:27017"),
            agents_database=os.environ.get("AGENTS_DATABASE", "agents"),
        )
