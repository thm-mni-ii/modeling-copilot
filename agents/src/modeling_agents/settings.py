import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    agents_home: Path
    mongodb_uri: str
    agents_database: str
    session_id: str | None
    definition_id: str
    model_id: str | None
    port: int
    agents_image: str | None
    agents_service_key: str
    idle_timeout_seconds: int
    reaper_interval_seconds: int
    namespace: str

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
            session_id=os.environ.get("SESSION_ID") or None,  # required only by the session server
            # local dev fallback; in a pod the definition comes from the session document
            definition_id=os.environ.get("DEFINITION_ID", "baseline-assistant"),
            model_id=os.environ.get("MODEL_ID") or None,
            port=int(os.environ.get("PORT", "8080")),
            agents_image=os.environ.get("AGENTS_IMAGE") or None,
            agents_service_key=os.environ.get("AGENTS_SERVICE_KEY", ""),
            idle_timeout_seconds=int(os.environ.get("IDLE_TIMEOUT_SECONDS", "900")),
            reaper_interval_seconds=int(os.environ.get("REAPER_INTERVAL_SECONDS", "30")),
            namespace=os.environ.get("POD_NAMESPACE", "agent-runtime"),
        )
