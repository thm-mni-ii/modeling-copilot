"""Deterministic acceptance checks: no network, real students, MongoDB or model download."""

import asyncio
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agents/src"))
os.environ["AGENTS_HOME"] = str(ROOT / "agents")
os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import ValidationError

from modeling_agents.builder import build_agent
from modeling_agents.definition_io import export_definition, read_definition_file
from modeling_agents.definitions import definition_hash, load_definition
from modeling_agents.models import FakeChatModel, ModelSpec
from modeling_agents.runtime.tutor_output import publish_tutor_output
from modeling_agents.tutor_context import LearningEvidence, TutorContext
from modeling_agents.tutor_demo import DemoSession, run_demo
from modeling_agents.demo_report import write_html_report
from modeling_agents.tutor_response import tutor_message_event, tutor_response_schema


class ScriptedModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self.bind(**kwargs)


class PromptRecorder(BaseCallbackHandler):
    def __init__(self):
        self.prompts = []

    def on_chat_model_start(self, serialized, messages, **kwargs):
        self.prompts.append("\n".join(message.text for batch in messages for message in batch if message.type == "system"))


class Checks(unittest.TestCase):
    def setUp(self):
        self.definition = load_definition("adaptive-modeling-tutor")
        self.context = TutorContext(
            assignment="Each order belongs to one customer.",
            requested_support="substantial",
            learning_evidence=[LearningEvidence(concept="entity", observation="Unfamiliar term in this synthetic fixture.", source="student_report")],
        )

    def build_scripted(self, responses, checkpointer=None):
        model = ScriptedModel(responses=[AIMessage(content=json.dumps(reply)) for reply in responses])
        spec = ModelSpec(id="local", provider="openai_compatible", context_window=32768, structured_output="provider")
        with patch("modeling_agents.builder.create_chat_model", return_value=(model, spec)):
            return build_agent(self.definition, checkpointer=checkpointer or InMemorySaver())

    def reply(self, text="What evidence supports your choice?", action="ask_question"):
        return {"action": action, "student_message": text, "needs_more_context": True}

    def test_01_existing_definition_hash_and_prompt_compatibility(self):
        baseline = load_definition("baseline-assistant")
        before_extension = baseline.model_dump(mode="json", exclude={"tutoring", "skills", "subagents", "memory", "policy"})
        old_hash = hashlib.sha256(json.dumps(before_extension, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(definition_hash(baseline), old_hash)
        self.assertIsNone(baseline.tutoring)

    def test_02_definition_exports_round_trip_and_refuse_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            for suffix in ["json", "yaml"]:
                path = Path(folder) / f"tutor.{suffix}"
                export_definition(self.definition, path)
                loaded = read_definition_file(path)
                self.assertEqual(loaded, self.definition)
                self.assertEqual(definition_hash(loaded), definition_hash(self.definition))
                with self.assertRaises(FileExistsError):
                    export_definition(self.definition, path)

    def test_03_response_contract_rejects_bad_actions_empty_text_and_extra_fields(self):
        policy = self.definition.tutoring.model_copy(update={"allowed_actions": ["ask_question"]})
        schema = tutor_response_schema(policy)
        for bad in [self.reply(action="give_hint"), self.reply(text="   "), {**self.reply(), "internal_reasoning": "not a response field"}]:
            with self.assertRaises(ValidationError):
                schema.model_validate(bad)

    def test_04_native_agent_receives_context_and_keeps_sessions_separate(self):
        recorder = PromptRecorder()
        agent = self.build_scripted([self.reply()])
        config = {"configurable": {"thread_id": str(uuid4())}, "callbacks": [recorder]}
        result = agent.invoke({"messages": [{"role": "user", "content": "Help me start."}], "tutor_context": self.context.model_dump(mode="json")}, config=config)
        self.assertIsInstance(result["structured_response"], dict)
        self.assertEqual(result["structured_response"]["action"], "ask_question")
        self.assertEqual(result["tutor_context"], self.context.model_dump(mode="json"))
        self.assertTrue(any("Unfamiliar term in this synthetic fixture." in prompt for prompt in recorder.prompts))
        self.assertFalse(agent.get_state({"configurable": {"thread_id": str(uuid4())}}).values)

    def test_05_runtime_stream_publishes_validated_message_and_retains_follow_up_context(self):
        async def exercise():
            agent = self.build_scripted([self.reply("First teaching intervention."), self.reply("Different follow-up intervention.")])
            runtime = DemoSession(self.definition, agent, str(uuid4()))
            await runtime._run("turn-1", "Help me start.", self.context)
            await runtime._run("turn-2", "I am still stuck.")
            events = runtime.recorded_events
            replies = [event["data"] for event in events if event["type"] == "message"]
            self.assertEqual([reply["text"] for reply in replies], ["First teaching intervention.", "Different follow-up intervention."])
            self.assertEqual(sum(event["type"] == "run_completed" for event in events), 2)
            self.assertFalse(any(event["type"] in {"message_delta", "run_failed"} for event in events))
            state = (await agent.aget_state(runtime.config)).values
            self.assertEqual(state["tutor_context"], self.context.model_dump(mode="json"))
            self.assertEqual(sum(message.type == "human" for message in state["messages"]), 2)
        asyncio.run(exercise())

    def test_06_missing_fresh_response_fails_even_after_previous_success(self):
        class NoResponse:
            async def astream(self, *args, **kwargs):
                yield {"type": "messages", "data": (AIMessage(content="Do not show this raw output."), {})}

        async def exercise():
            runtime = DemoSession(self.definition, self.build_scripted([self.reply()]), str(uuid4()))
            await runtime._run("good", "First turn.", self.context)
            runtime.recorded_events.clear()
            runtime.agent = NoResponse()
            with contextlib.redirect_stderr(io.StringIO()):
                await runtime._run("bad", "Second turn.")
            kinds = [event["type"] for event in runtime.recorded_events]
            self.assertIn("run_failed", kinds)
            self.assertNotIn("run_completed", kinds)
            self.assertNotIn("message", kinds)
            self.assertNotIn("message_delta", kinds)
            self.assertEqual(runtime.run_state, "idle")
        asyncio.run(exercise())

    def test_07_malformed_response_cannot_publish_student_text(self):
        async def exercise():
            runtime = DemoSession(self.definition, None, "synthetic")
            part = {"type": "updates", "data": {"model": {"structured_response": self.reply(action="solve_assignment"), "messages": [AIMessage(content="unsafe raw text")]}}}
            with self.assertRaises(ValidationError):
                await publish_tutor_output(runtime, "run", part)
            self.assertEqual(runtime.recorded_events, [])
        asyncio.run(exercise())

    def test_08_diagnostic_tool_events_survive_but_formatting_tool_events_do_not(self):
        async def exercise():
            runtime = DemoSession(self.definition, None, "synthetic")
            messages = [
                AIMessage(content="", tool_calls=[{"name": "diagnose", "args": {}, "id": "d1", "type": "tool_call"}, {"name": "TutorResponse", "args": {}, "id": "r1", "type": "tool_call"}]),
                ToolMessage(content="finding", name="diagnose", tool_call_id="d1"),
                ToolMessage(content="internal formatting", name="TutorResponse", tool_call_id="r1"),
            ]
            await publish_tutor_output(runtime, "run", {"type": "updates", "data": {"tools": {"messages": messages}}})
            self.assertEqual([event["type"] for event in runtime.recorded_events], ["tool_call", "tool_result"])
            self.assertTrue(all(event["data"]["name"] == "diagnose" for event in runtime.recorded_events))
        asyncio.run(exercise())

    def test_09_baseline_still_streams_and_completes(self):
        async def exercise():
            definition = load_definition("baseline-assistant")
            runtime = DemoSession(definition, build_agent(definition, checkpointer=InMemorySaver()), str(uuid4()))
            await runtime._run("baseline", "Hello.")
            kinds = [event["type"] for event in runtime.recorded_events]
            self.assertIn("message_delta", kinds)
            self.assertIn("run_completed", kinds)
            self.assertNotIn("run_failed", kinds)
            self.assertTrue(any(event["type"] == "message" and "Fake reply" in event["data"]["text"] for event in runtime.recorded_events))
        asyncio.run(exercise())

    def test_10_trusted_context_is_validated_and_not_added_to_baseline(self):
        with self.assertRaises(ValidationError):
            TutorContext.model_validate({"learning_evidence": [{"concept": "entity", "observation": "x", "source": "verified_by_magic"}]})
        async def exercise():
            baseline = load_definition("baseline-assistant")
            runtime = DemoSession(baseline, None, "synthetic")
            with self.assertRaises(ValueError):
                await runtime.start_run("hello", None, tutor_context=self.context)
        asyncio.run(exercise())

    def test_11_html_transcript_escapes_generated_content(self):
        report = {"execution_status": "completed_requires_human_review", "definition": {"id": "synthetic"},
                  "model_registry_id": "scripted acceptance fixture", "checkpoint_backend": "memory",
                  "transport": "synthetic test", "created_at": "synthetic", "cases": [
                      {"id": "escaping", "session_id": "synthetic", "review_checklist": ["Review manually"], "turns": [
                          {"student_message": "<script>alert(1)</script>", "duration_seconds": 0,
                           "events": [{"type": "message", "data": {"action": "ask_question", "text": "<img src=x onerror=alert(1)>"}}]}
                      ]}
                  ]}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report.html"
            write_html_report(report, path)
            rendered = path.read_text(encoding="utf-8")
            self.assertIn("&lt;script&gt;", rendered)
            self.assertNotIn("<script>", rendered)
            self.assertNotIn("<img src=x", rendered)

    def test_12_demonstration_runner_records_all_cases_without_claiming_quality(self):
        # Scripted model fixtures exercise the runner, not pedagogical adaptation.
        def resolver(model_id):
            return (ScriptedModel(responses=[AIMessage(content=json.dumps(self.reply("Scripted acceptance fixture, not a live tutoring result.")))]),
                    ModelSpec(id=model_id, provider="openai_compatible", context_window=32768, structured_output="provider"))
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "fixture-report.json"
            args = SimpleNamespace(definition="adaptive-modeling-tutor", model=None, scenario="all", memory="memory", output=output)
            with patch("modeling_agents.builder.create_chat_model", side_effect=resolver), contextlib.redirect_stdout(io.StringIO()):
                code = asyncio.run(run_demo(args))
            self.assertEqual(code, 0)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["execution_status"], "completed_requires_human_review")
            self.assertEqual(report["pedagogical_review"], "unreviewed")
            self.assertEqual(len(report["cases"]), 3)
            self.assertEqual(len({case["session_id"] for case in report["cases"]}), 3)
            self.assertTrue(all(case["context_retained"] for case in report["cases"]))
            self.assertEqual(report["cases"][-1]["stored_student_turns"], 2)
            self.assertTrue(output.with_suffix(".html").is_file())


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    from test_builder import BuilderChecks
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(BuilderChecks))
    from test_governance import GovernanceChecks
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(GovernanceChecks))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "checks_run": result.testsRun,
              "failures": len(result.failures), "errors": len(result.errors), "passed": result.wasSuccessful(),
              "scope": "Deterministic builder API and framework/runtime acceptance with scripted model fixtures. No live model, MongoDB, browser, Kubernetes or pedagogical-effectiveness claim."}
    output = ROOT / ".local/tmp/adaptive-tutor/check-report.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nCheck report: {output}")
    raise SystemExit(0 if result.wasSuccessful() else 1)
