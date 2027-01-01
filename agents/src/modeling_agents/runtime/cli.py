import argparse
import asyncio
import sys

from ..builder import build_agent, run_input
from ..context import RunContext
from ..definitions import definition_hash, load_definition
from ..persistence import create_resources
from ..settings import Settings


def _print_context(snapshot: dict) -> None:
    kind = "exact" if snapshot["exact"] else "estimate"
    segments = " ".join(f"{k}={v}" for k, v in snapshot["segments"].items())
    print(f"\n[context] {snapshot['used']}/{snapshot['context_window']} ({kind}) segments: {segments}")


def _handle(part: dict) -> None:
    if part["type"] == "messages":
        chunk, _ = part["data"]
        if chunk.type in ("ai", "AIMessageChunk") and chunk.text:
            print(chunk.text, end="", flush=True)
    elif part["type"] == "custom":
        if part["data"].get("type") == "context_snapshot":
            _print_context(part["data"])
    elif part["type"] == "updates":
        for update in part["data"].values():
            for message in update.get("messages", []) if isinstance(update, dict) else []:
                if message.type == "tool":
                    print(f"\n[tool] {message.name}({message.tool_call_id}) -> {message.content}")
                elif message.type == "ai":
                    for call in message.tool_calls:
                        print(f"\n[tool] {call['name']}({call['args']}) called")


async def _run(args: argparse.Namespace) -> None:
    settings = Settings.from_env()
    definition = load_definition(args.definition)
    if args.model:
        definition = definition.model_copy(update={"model": args.model})
    agent = build_agent(definition, create_resources(settings, definition, None))
    config = {"configurable": {"thread_id": args.session}}
    stored = (await agent.aget_state(config)).values.get("messages", [])
    print(
        f"{definition.id}@{definition.version} hash={definition_hash(definition)[:12]} "
        f"model={definition.model} stored_messages={len(stored)}"
    )
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        async for part in agent.astream(
            run_input(definition, line),
            config,
            context=RunContext(),
            stream_mode=["messages", "custom", "updates"],
            version="v2",
        ):
            _handle(part)
        for entry in (await agent.aget_state(config)).interrupts:
            print(f"\n[waiting] {entry.value} (answer in the session server; the next line starts a new run)")
        print()


def main() -> int:
    parser = argparse.ArgumentParser(prog="modeling_agents.runtime.cli")
    parser.add_argument("--session", required=True)
    parser.add_argument("--definition", default="baseline-assistant")
    parser.add_argument("--model")
    args = parser.parse_args()
    try:
        asyncio.run(_run(args))
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
