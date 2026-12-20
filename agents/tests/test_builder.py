"""Local builder acceptance; model outputs are explicitly scripted fixtures."""

import asyncio
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agents/src"))
os.environ["AGENTS_HOME"] = str(ROOT / "agents")

import yaml
from fastapi.testclient import TestClient
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage

from modeling_agents.authoring import DefinitionStore
from modeling_agents.builder_ui import create_app
from modeling_agents.definitions import Definition, definition_document, definition_hash, load_definition
from modeling_agents.models import ModelSpec


class ScriptedModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self.bind(**kwargs)


class BuilderChecks(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {
            "LOCAL_MODEL_BASE_URL": "http://127.0.0.1:11434/v1", "LOCAL_MODEL": "fictional-model-for-fixtures",
            "ROUTER_BASE_URL": "http://127.0.0.1:9999/private", "ROUTER_MODEL": "fictional-router-model",
            "ROUTER_API_KEY": "SECRET_SENTINEL_NOT_FOR_EXPORT",
        })
        self.environment.start()
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.client = TestClient(create_app(self.root / "saved"))
        self.client.__enter__()
        self.definition = definition_document(load_definition("adaptive-modeling-tutor"))
        self.definition["id"] = "meeting-tutor"
        self.definition["skills"] = [{"name": "one-step", "content": "Give one helpful intervention and let the student respond."}]
        self.context = {"assignment": "Model customers placing orders. Each order belongs to one customer.",
                        "requested_support": "substantial", "learning_evidence": [{"concept": "entity", "observation": "Unfamiliar term in this fictional case.", "source": "student_report"}]}

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.folder.cleanup()
        self.environment.stop()

    def native_model(self, messages):
        model = ScriptedModel(responses=[AIMessage(content=json.dumps({"action": "ask_question", "tutor_reply": text, "needs_more_context": True})) for text in messages])
        spec = ModelSpec(id="local", provider="openai_compatible", context_window=32768, structured_output="provider")
        return patch("modeling_agents.builder.create_chat_model", return_value=(model, spec))

    def wait(self, id):
        for attempt in range(150):
            response = self.client.get(f"/api/previews/{id}")
            self.assertEqual(response.status_code, 200)
            data = response.json()
            if data["state"] not in {"queued", "running"}:
                return data
            time.sleep(0.01)
        self.fail("The scripted local test did not finish.")

    def test_builder_01_page_assets_and_catalog(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertIn("Tutor Builder", self.client.get("/").text)
        self.assertEqual(self.client.get("/static/app.js").status_code, 200)
        response = self.client.get("/api/catalog")
        self.assertEqual(response.status_code, 200)
        text = response.text
        self.assertNotIn("SECRET_SENTINEL_NOT_FOR_EXPORT", text)
        self.assertNotIn("http://127.0.0.1:9999/private", text)
        self.assertTrue(any(model["id"] == "local" and model["preview_supported"] for model in response.json()["models"]))

    def test_builder_02_validate_educator_fields_and_skills(self):
        response = self.client.post("/api/definitions/validate", json=self.definition)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["definition"]["skills"][0]["name"], "one-step")

    def test_builder_03_export_import_both_formats_preserve_definition(self):
        hashes = []
        for format in ["json", "yaml"]:
            exported = self.client.post(f"/api/definitions/export/{format}", json=self.definition)
            self.assertEqual(exported.status_code, 200, exported.text)
            self.assertIn(f"meeting-tutor.{format}", exported.headers["content-disposition"])
            self.assertNotIn("SECRET_SENTINEL_NOT_FOR_EXPORT", exported.text)
            imported = self.client.post("/api/definitions/import", json={"text": exported.text, "format": format})
            self.assertEqual(imported.status_code, 200, imported.text)
            hashes.append(imported.json()["hash"])
            self.assertEqual(imported.json()["definition"]["tutoring"], self.definition["tutoring"])
        self.assertEqual(hashes[0], hashes[1])

    def test_builder_04_saved_versions_survive_store_recreation(self):
        saved = self.client.post("/api/definitions", json=self.definition)
        self.assertEqual(saved.status_code, 201, saved.text)
        store = DefinitionStore(self.root / "saved")
        self.assertEqual(store.read("meeting-tutor", 1).id, "meeting-tutor")
        self.assertEqual(len(self.client.get("/api/definitions").json()), 1)
        loaded = self.client.get("/api/definitions/meeting-tutor/versions/1")
        self.assertEqual(loaded.json()["hash"], saved.json()["hash"])

    def test_builder_05_versions_are_immutable_but_identical_save_is_safe(self):
        self.assertEqual(self.client.post("/api/definitions", json=self.definition).status_code, 201)
        self.assertEqual(self.client.post("/api/definitions", json=self.definition).status_code, 201)
        self.definition["description"] = "Different content"
        self.assertEqual(self.client.post("/api/definitions", json=self.definition).status_code, 409)
        self.definition["version"] = 2
        self.assertEqual(self.client.post("/api/definitions", json=self.definition).status_code, 201)

    def test_builder_06_invalid_or_unregistered_definitions_are_rejected(self):
        for changed in [{"id": "../../outside"}, {"model": "arbitrary-unregistered-model"}, {"tools": ["unregistered_tool"]}, {"version": 0}, {"instructions": "   "}, {"limits": {"max_model_calls": 21}}]:
            definition = {**self.definition, **changed}
            response = self.client.post("/api/definitions", json=definition)
            self.assertEqual(response.status_code, 422, response.text)
        self.assertFalse((self.root / "saved").exists())

    def test_builder_07_duplicate_skills_and_unknown_keys_are_rejected(self):
        definition = {**self.definition, "skills": self.definition["skills"] * 2}
        self.assertEqual(self.client.post("/api/definitions/validate", json=definition).status_code, 422)
        definition = {**self.definition, "api_key": "not-allowed"}
        self.assertEqual(self.client.post("/api/definitions/validate", json=definition).status_code, 422)

    def test_builder_08_safe_import_rejects_python_yaml_tags(self):
        response = self.client.post("/api/definitions/import", json={"text": "!!python/object/apply:os.system ['not-executed']", "format": "yaml"})
        self.assertEqual(response.status_code, 422)

    def test_builder_09_cross_origin_posts_are_rejected(self):
        response = self.client.post("/api/definitions", json=self.definition, headers={"Origin": "https://unrelated.example"})
        self.assertEqual(response.status_code, 403)

    def test_builder_10_exported_file_runs_and_follow_up_keeps_same_session(self):
        exported = self.client.post("/api/definitions/export/yaml", json=self.definition)
        imported = self.client.post("/api/definitions/import", json={"text": exported.text, "format": "yaml"}).json()
        with self.native_model(["First synthetic response.", "Follow-up synthetic response."]):
            started = self.client.post("/api/previews", json={"definition": imported["definition"], "context": self.context, "message": "Help me start."})
            self.assertEqual(started.status_code, 202, started.text)
            id = started.json()["id"]
            self.assertEqual(started.json()["definition_hash"], imported["hash"])
            first = self.wait(id)
            self.assertEqual(first["state"], "idle", str(first))
            self.assertEqual(self.client.post(f"/api/previews/{id}/turns", json={"message": "I am still stuck."}).status_code, 202)
            second = self.wait(id)
            replies = [event["data"]["text"] for event in second["events"] if event["type"] == "message"]
            self.assertEqual(replies, ["First synthetic response.", "Follow-up synthetic response."])
            self.assertEqual(second["id"], id)
            self.assertEqual(second["definition_hash"], imported["hash"])

    def test_builder_11_preview_has_no_raw_json_or_model_credentials(self):
        with self.native_model(["A message directly for the student."]):
            response = self.client.post("/api/previews", json={"definition": self.definition, "context": self.context, "message": "Help."})
            result = self.wait(response.json()["id"])
            serialized = json.dumps(result)
            self.assertNotIn("SECRET_SENTINEL_NOT_FOR_EXPORT", serialized)
            self.assertNotIn('"tutor_reply"', serialized)
            self.assertEqual([event["data"]["text"] for event in result["events"] if event["type"] == "message"], ["A message directly for the student."])

    def test_builder_12_reject_blank_message_and_fake_tutoring_test(self):
        response = self.client.post("/api/previews", json={"definition": self.definition, "context": self.context, "message": "  "})
        self.assertEqual(response.status_code, 422)
        definition = {**self.definition, "model": "fake"}
        response = self.client.post("/api/previews", json={"definition": definition, "context": self.context, "message": "Help."})
        self.assertEqual(response.status_code, 422)

    def test_builder_13_inline_skills_reach_actual_agent_prompt(self):
        from langgraph.checkpoint.memory import InMemorySaver
        from modeling_agents.builder import build_agent
        seen = []
        class Capture(BaseCallbackHandler):
            def on_chat_model_start(self, serialized, messages, **kwargs):
                seen.extend(message.text for batch in messages for message in batch if message.type == "system")
        with self.native_model(["A synthetic question."]):
            definition = Definition.model_validate(self.definition)
            agent = build_agent(definition, checkpointer=InMemorySaver())
            agent.invoke({"messages": [{"role": "user", "content": "Help."}]}, config={"configurable": {"thread_id": "skill-check"}, "callbacks": [Capture()]})
        self.assertTrue(any("Give one helpful intervention and let the student respond." in prompt for prompt in seen))

    def test_builder_14_exported_yaml_loads_with_existing_runtime_id_loader(self):
        exported = self.client.post("/api/definitions/export/yaml", json=self.definition)
        home = self.root / "runtime-home"
        (home / "definitions").mkdir(parents=True)
        (home / "definitions/meeting-tutor.yaml").write_text(exported.text, encoding="utf-8")
        with patch.dict(os.environ, {"AGENTS_HOME": str(home)}):
            definition = load_definition("meeting-tutor")
        self.assertEqual(definition_hash(definition), exported.headers["x-definition-hash"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
