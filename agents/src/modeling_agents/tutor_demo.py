"""Developer demonstration of real tutor turns through the session runtime.

Records events locally instead of opening a browser socket or using EventStore.
The default checkpointer is in-memory. Model calls are real; no canned replies.
"""

import argparse
import os
import asyncio
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from .builder import build_agent
from .definitions import definition_hash, load_definition
from .demo_report import write_html_report
from .models import load_model_specs
from .persistence import create_checkpointer
from .runtime.session import SessionRuntime
from .settings import Settings
from .tutor_context import TutorContext


class DemoSession(SessionRuntime):
    """Use the real run/output path with a local, inspectable event recorder."""

    def __init__(self, definition, agent, session_id):
        self.definition = definition
        self.agent = agent
        self.session_id = session_id
        self.owner_id = None
        self.callbacks = []
        self.config = {"configurable": {"thread_id": session_id}}
        self.run_state = "idle"
        self.recorded_events = []

    async def emit(self, type, data, persist=True):
        self.recorded_events.append({"type": type, "data": data, "persist_requested": persist})


async def run_demo(args):
    settings = Settings.from_env()
    definition = load_definition(args.definition)
    if definition.tutoring is None:
        raise ValueError("Select a definition with tutoring settings.")
    if args.model:
        definition = definition.model_copy(update={"model": args.model})
    specs = load_model_specs()
    if definition.model not in specs or specs[definition.model].provider == "fake":
        raise ValueError("Live demonstration requires a registered real model, not fake.")

    fixture_path = settings.agents_home / "demo" / "tutor-cases.json"
    cases = json.loads(fixture_path.read_text(encoding="utf-8-sig"))["cases"]
    selected = [case for case in cases if args.scenario == "all" or case["id"] == args.scenario]
    checkpointer = create_checkpointer(settings) if args.memory == "mongo" else InMemorySaver()
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "definition": definition.model_dump(mode="json", exclude_none=True),
        "definition_hash": definition_hash(definition),
        "model_registry_id": definition.model,
        "model_name": os.path.expandvars(specs[definition.model].model or definition.model),
        "model_provider": specs[definition.model].provider,
        "checkpoint_backend": args.memory,
        "transport": "Local event recorder using SessionRuntime._run; no browser WebSocket or EventStore",
        "pedagogical_review": "unreviewed",
        "cases": [],
    }
    print("REAL MODEL DEMONSTRATION — fictional students", flush=True)
    print(f"Memory: {args.memory}; browser/API/Pod integration is not exercised.", flush=True)
    failed = False
    try:
        for case in selected:
            session_id = str(uuid.uuid4())
            runtime = DemoSession(definition, build_agent(definition, checkpointer=checkpointer), session_id)
            context = TutorContext.model_validate(case["context"])
            entry = {"id": case["id"], "session_id": session_id, "context": context.model_dump(mode="json"),
                     "review_checklist": case["review"], "review_status": "unreviewed", "turns": []}
            report["cases"].append(entry)
            print(f"\n--- {case['title']} ---", flush=True)
            for number, message in enumerate(case["messages"], 1):
                print(f"\nSTUDENT {number}: {message}", flush=True)
                start = len(runtime.recorded_events)
                started = time.perf_counter()
                await runtime._run(str(uuid.uuid4()), message, context if number == 1 else None)
                events = runtime.recorded_events[start:]
                entry["turns"].append({"student_message": message, "duration_seconds": round(time.perf_counter() - started, 2), "events": events})
                errors = [event for event in events if event["type"] == "run_failed"]
                replies = [event["data"] for event in events if event["type"] == "message"]
                if errors or not replies:
                    failed = True
                    print("FAILED: No valid completed tutor turn. See report.", flush=True)
                    break
                for reply in replies:
                    print(f"ACTION: {reply['action']}", flush=True)
                    print(f"TUTOR: {reply['text']}", flush=True)
                if any(event["type"] == "message_delta" for event in events):
                    raise AssertionError("Unvalidated tutor chunks reached the output.")
            state = (await runtime.agent.aget_state(runtime.config)).values
            entry["stored_student_turns"] = sum(message.type == "human" for message in state.get("messages", []))
            entry["context_retained"] = state.get("tutor_context") == context.model_dump(mode="json")
            print("HUMAN REVIEW:", flush=True)
            for criterion in case["review"]:
                print(f"- {criterion}", flush=True)
        report["execution_status"] = "failed" if failed else "completed_requires_human_review"
        return 1 if failed else 0
    except Exception as error:
        report["execution_status"] = "failed"
        report["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\nReport: {args.output}", flush=True)
        html_output = args.output.with_suffix(".html")
        write_html_report(report, html_output)
        print(f"Readable transcript: {html_output}", flush=True)
        if args.memory == "mongo":
            checkpointer.client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--definition", default="adaptive-modeling-tutor")
    parser.add_argument("--model", help="Optional registered model override; credentials stay in runtime configuration.")
    parser.add_argument("--scenario", choices=["beginner", "experienced", "follow-up", "all"], default="all")
    parser.add_argument("--memory", choices=["memory", "mongo"], default="memory")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    parser.add_argument("--output", type=Path, default=Path(".local/tmp/tutor-demo") / f"report-{stamp}.json")
    args = parser.parse_args()
    try:
        return asyncio.run(run_demo(args))
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
