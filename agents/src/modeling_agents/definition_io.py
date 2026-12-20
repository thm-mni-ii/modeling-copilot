"""Validate and export the shared runtime's definition format (no model calls)."""

import argparse
import json
from pathlib import Path

import yaml

from .definitions import Definition, definition_document, definition_hash, load_definition


def read_definition_file(path: Path) -> Definition:
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        value = json.loads(text)
    elif path.suffix.lower() in {".yaml", ".yml"}:
        value = yaml.safe_load(text)
    else:
        raise ValueError("Definition files must use .json, .yaml or .yml.")
    return Definition.model_validate(value)


def export_definition(definition: Definition, output: Path, *, overwrite: bool = False) -> None:
    data = definition_document(definition)
    if output.suffix.lower() == ".json":
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    elif output.suffix.lower() in {".yaml", ".yml"}:
        text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    else:
        raise ValueError("Output must use .json, .yaml or .yml.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w" if overwrite else "x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate")
    validate.add_argument("file", type=Path)
    export = commands.add_parser("export")
    source = export.add_mutually_exclusive_group(required=True)
    source.add_argument("--definition")
    source.add_argument("--file", type=Path)
    export.add_argument("--output", type=Path, required=True)
    export.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "validate":
            definition = read_definition_file(args.file)
        else:
            definition = read_definition_file(args.file) if args.file else load_definition(args.definition)
            export_definition(definition, args.output, overwrite=args.overwrite)
            print(f"Exported: {args.output}")
        print(f"VALID: {definition.id}@{definition.version} hash={definition_hash(definition)}")
        return 0
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"ERROR: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
