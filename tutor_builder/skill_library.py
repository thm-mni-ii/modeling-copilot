"""Native Agent Skills documents, available as per-subagent source paths."""
import re
from pathlib import Path

import yaml
from deepagents.backends.utils import create_file_data

ROOT = Path(__file__).resolve().parent / "skills"
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def source(name):
    return f"/skills/{name}/"


def _metadata(name, description, instructions):
    if not isinstance(name, str) or len(name) > 64 or not NAME.fullmatch(name):
        raise ValueError("Skill names use lowercase letters, numbers and single hyphens (maximum 64 characters).")
    if not isinstance(description, str) or not description.strip() or len(description) > 1024:
        raise ValueError("Skill description must contain 1–1024 characters.")
    if not isinstance(instructions, str) or not instructions.strip():
        raise ValueError("Skill instructions are required.")
    return {"name": name, "description": description.strip(), "instructions": instructions.strip(),
            "source": source(name)}


def catalog():
    """Only real SKILL.md documents are catalogued, never agent YAML files."""
    result = {}
    if ROOT.is_symlink():
        raise ValueError("Skill library must not be a symlink.")
    for path in sorted(ROOT.glob("*/SKILL.md")):
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError(f"Symlinks are not supported in the skill library: {path.parent.name}")
        raw = path.read_text(encoding="utf-8-sig")
        if len(raw.encode("utf-8")) > 100000:
            raise ValueError(f"Skill document too large: {path.parent.name}")
        parts = re.split(r"^---[ \t]*$", raw, maxsplit=2, flags=re.MULTILINE)
        if len(parts) != 3 or parts[0].strip():
            raise ValueError(f"Missing native skill frontmatter: {path.parent.name}")
        front = yaml.safe_load(parts[1])
        if not isinstance(front, dict) or front.get("name") != path.parent.name:
            raise ValueError(f"Skill name must match its directory: {path.parent.name}")
        meta = _metadata(front.get("name"), front.get("description"), parts[2])
        result[meta["source"]] = {**meta, "document": raw}
    return result


def create(name, description, instructions):
    """Save a new standalone native skill; never overwrite existing source."""
    meta = _metadata(name, description, instructions)
    document = "---\n" + yaml.safe_dump({"name": name, "description": meta["description"]},
                                          sort_keys=False, allow_unicode=True) + "---\n\n" + meta["instructions"] + "\n"
    if len(document.encode("utf-8")) > 100000:
        raise ValueError("Skill document is too large.")
    if ROOT.is_symlink():
        raise ValueError("Skill library must not be a symlink.")
    ROOT.mkdir(exist_ok=True)
    directory = ROOT / name
    try:
        directory.mkdir()
    except FileExistsError as exc:
        raise ValueError("A skill with this name already exists.") from exc
    with (directory / "SKILL.md").open("x", encoding="utf-8", newline="\n") as file:
        file.write(document)
    return {**meta, "document": document}


def selected_documents(definition):
    library = catalog()
    sources = {path for agent in definition.get("subagents", []) for path in agent.get("skills", [])}
    return {path: library[path] for path in sorted(sources)}


def files(definition, documents=None):
    """Seed native StateBackend files before invocation; skill bodies remain native."""
    documents = selected_documents(definition) if documents is None else documents
    # Deep Agents discovers child skill folders inside each independently
    # attachable source. Repository files remain at skills/<name>/SKILL.md.
    return {path + entry["name"] + "/SKILL.md": create_file_data(entry["document"])
            for path, entry in documents.items()}
