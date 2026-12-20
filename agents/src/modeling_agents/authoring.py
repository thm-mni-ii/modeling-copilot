"""Local developer/educator authoring; the shared Definition remains the contract."""

import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from threading import RLock

import yaml

from .definitions import Definition, definition_document, definition_hash
from .models import load_model_specs
from .tools import TOOLS


def validate_authored_definition(definition: Definition) -> Definition:
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,79}", definition.id):
        raise ValueError("Definition ID must start with a lowercase letter and contain only lowercase letters, digits and hyphens (maximum 80 characters).")
    if definition.version < 1:
        raise ValueError("Version must be at least 1.")
    if not definition.description.strip() or not definition.instructions.strip():
        raise ValueError("Description and instructions cannot be blank.")
    if len(definition.instructions) > 20000 or len(definition.description) > 1000:
        raise ValueError("Instructions or description are too long.")
    if definition.tutoring is None or not definition.tutoring.learning_goal.strip():
        raise ValueError("A tutor learning goal and teaching settings are required.")
    if definition.limits.max_model_calls > 20:
        raise ValueError("This local builder permits at most 20 model calls per turn.")
    if definition.model not in load_model_specs():
        raise ValueError("Choose a model from the runtime registry.")
    if not set(definition.tools).issubset(TOOLS):
        raise ValueError("Choose tools from the runtime registry.")
    if len(definition.tools) != len(set(definition.tools)):
        raise ValueError("Duplicate tool names are not allowed.")
    names = [skill.name for skill in definition.skills]
    if len(names) != len(set(names)):
        raise ValueError("Skill names must be unique.")
    from .governance_validation import validate_governance
    return validate_governance(definition)


def parse_definition(text: str, format: str) -> Definition:
    raw = json.loads(text) if format == "json" else yaml.safe_load(text)
    return validate_authored_definition(Definition.model_validate(raw))


def render_definition(definition: Definition, format: str) -> str:
    validate_authored_definition(definition)
    data = definition_document(definition)
    if format == "json":
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if format != "yaml":
        raise ValueError("Select JSON or YAML.")
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


class DefinitionStore:
    """Immutable saved versions outside tracked source. Never edits a runtime registry."""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.lock = RLock()

    def path(self, id: str, version: int) -> Path:
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,79}", id) or version < 1:
            raise ValueError("Invalid definition ID or version.")
        path = (self.root / id / f"v{version}").resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Definition path leaves the local storage folder.")
        return path

    def save(self, definition: Definition) -> dict:
        validate_authored_definition(definition)
        destination = self.path(definition.id, definition.version)
        with self.lock:
            if destination.exists():
                previous = self.read(definition.id, definition.version)
                if definition_hash(previous) != definition_hash(definition):
                    raise FileExistsError("This version is already saved with different settings. Increase the version number.")
                return self.summary(previous)
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary = Path(tempfile.mkdtemp(prefix=".draft-", dir=destination.parent))
            try:
                for format in ("json", "yaml"):
                    (temporary / f"definition.{format}").write_text(render_definition(definition, format), encoding="utf-8", newline="\n")
                os.rename(temporary, destination)
            finally:
                if temporary.exists():
                    shutil.rmtree(temporary)
        return self.summary(definition)

    def read(self, id: str, version: int) -> Definition:
        return parse_definition((self.path(id, version) / "definition.json").read_text(encoding="utf-8"), "json")

    @staticmethod
    def summary(definition: Definition) -> dict:
        return {"id": definition.id, "version": definition.version, "description": definition.description, "hash": definition_hash(definition)}

    def list(self) -> list[dict]:
        if not self.root.exists():
            return []
        items = []
        for path in sorted(self.root.glob("*/v*/definition.json"), key=lambda path: path.stat().st_mtime, reverse=True)[:100]:
            try:
                definition = parse_definition(path.read_text(encoding="utf-8"), "json")
                items.append(self.summary(definition))
            except (OSError, ValueError, yaml.YAMLError):
                continue
        return items
