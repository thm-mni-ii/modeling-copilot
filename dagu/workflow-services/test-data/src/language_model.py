"""Ask a language model for JSON: the one in this image, or one of the AI server.

The AI server is shared. It gets one question at a time: this service handles requests one after another, asks the next
question only after the answer, and waits longer after every failure.
"""
import http.client
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

LOCAL_URL = "http://127.0.0.1:8099"
LOCAL_MODEL = {"name": "google/gemma-4-E4B-it-qat-q4_0-gguf", "revision": "4b4a2c1d584be7264f87aac328a1bc739ce81b6c", "file": "gemma-4-E4B_q4_0-it.gguf"}
AI_SERVER_URL = os.environ.get("AI_SERVER_URL", "").rstrip("/")
AI_SERVER_TOKEN = os.environ.get("AI_SERVER_TOKEN", "")
# Loading a model there can take minutes; a question sent meanwhile fails or stays unanswered.
BUSY = (408, 429, 500, 502, 503, 504)
WAITS = (10, 30, 60, 120)
ANSWER_SECONDS = 300
MODEL_PATH = os.environ.get("TEST_DATA_MODEL_PATH", "/models/model.gguf")
START_SECONDS = 180
CONTEXT = 8192
# An answer that has not ended by then only repeats itself.
MAX_TOKENS = 5000
TEMPERATURE = 0.7

_server: subprocess.Popen | None = None


def start() -> None:
    """Start the local model and wait until it answers."""
    global _server
    threads = os.environ.get("TEST_DATA_MODEL_THREADS", "2")
    _server = subprocess.Popen(
        ["/app/llama-server", "-m", MODEL_PATH, "-c", str(CONTEXT), "-t", threads, "-np", "1", "--jinja",
         # Earlier questions never come back; keeping them would take up to 8 GB.
         "--cache-ram", "0",
         "--host", "127.0.0.1", "--port", LOCAL_URL.rsplit(":", 1)[1], "--offline"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        if _server.poll() is not None:
            raise RuntimeError(f"the language model ended with exit code {_server.returncode}")
        try:
            with urllib.request.urlopen(f"{LOCAL_URL}/health", timeout=2):
                return
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(1)
    raise RuntimeError("the language model did not become ready")


def stop() -> None:
    """Free the memory of the model, several gigabytes; loading it again takes seconds and a run takes minutes."""
    global _server
    if _server is not None:
        _server.kill()
        _server.wait()
        _server = None


def numbered(schema: object) -> object:
    """The AI server writes the fields of an object in alphabetical order, but a total has to come before its groups."""
    if isinstance(schema, list):
        return [numbered(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    result = {key: value if key in ("enum", "required", "properties") else numbered(value) for key, value in schema.items()}
    if "properties" in schema:
        names = {name: f"{number:03d} {name}" for number, name in enumerate(schema["properties"], 1)}
        result["properties"] = {names[name]: numbered(value) for name, value in schema["properties"].items()}
        result["required"] = [names[name] for name in schema["required"]]
    return result


def unnumbered(answer: object) -> object:
    if isinstance(answer, list):
        return [unnumbered(item) for item in answer]
    return {key[4:]: unnumbered(value) for key, value in answer.items()} if isinstance(answer, dict) else answer


class Conversation:
    """Independent questions of one request, with a common time limit and count of tokens."""

    def __init__(self, seed: int, seconds: float, model: str | None = None):
        """`model` is a name on the AI server; None means the local model."""
        if model and not (AI_SERVER_URL and AI_SERVER_TOKEN):
            raise RuntimeError("the AI server is not set up; choose the local model")
        self.model = model
        self.seed, self.deadline = seed, time.monotonic() + seconds
        self.usage = {"questions": 0, "inputTokens": 0, "outputTokens": 0, "seconds": 0.0, "slowestSeconds": 0.0, "retries": 0}

    def ask(self, instruction: str, question: str, schema: dict) -> object:
        for attempt in range(2):
            try:
                return self._ask(instruction, question, schema, self.seed + attempt * 1000)
            except ValueError:
                # Cut off or not JSON; another seed usually gives a complete answer.
                if attempt:
                    raise

    def _ask(self, instruction: str, question: str, schema: dict, seed: int) -> object:
        body = {"messages": [{"role": "system", "content": instruction}, {"role": "user", "content": question}],
                "temperature": TEMPERATURE, "seed": seed, "max_tokens": MAX_TOKENS,
                "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": numbered(schema) if self.model else schema}}}
        body["chat_template_kwargs"] = {"enable_thinking": False}
        started = time.monotonic()
        answer = self._post(f"{LOCAL_URL}/v1", body, {}) if self.model is None else self._post_patiently(body | {"model": self.model})
        seconds = round(time.monotonic() - started, 1)
        self.usage["seconds"] = round(self.usage["seconds"] + seconds, 1)
        self.usage["slowestSeconds"] = max(self.usage["slowestSeconds"], seconds)
        self.usage["questions"] += 1
        self.usage["inputTokens"] += answer["usage"]["prompt_tokens"]
        self.usage["outputTokens"] += answer["usage"]["completion_tokens"]
        choice = answer["choices"][0]
        if choice["finish_reason"] != "stop":
            raise ValueError("the answer of the language model was cut off")
        content = json.loads(choice["message"]["content"])
        return unnumbered(content) if self.model else content

    def _post(self, url: str, body: dict, headers: dict, limit: float = float("inf")) -> dict:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise RuntimeError("the time limit is reached; ask for fewer rows")
        request = urllib.request.Request(f"{url}/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"} | headers)
        try:
            with urllib.request.urlopen(request, timeout=min(left, limit)) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if self.model and error.code in BUSY:
                raise
            if self.model and error.code in (401, 403, 404):
                raise RuntimeError(f"the AI server refused {self.model} ({error.code}); it may not offer this model at the moment") from error
            raise RuntimeError(f"the language model answered {error.code}: {error.read(300).decode(errors='replace')}") from error
        except TimeoutError as error:
            if limit < left:
                raise
            raise RuntimeError("the time limit is reached; ask for fewer rows") from error

    def _post_patiently(self, body: dict) -> dict:
        for wait in (*WAITS, None):
            try:
                return self._post(AI_SERVER_URL, body, {"Authorization": f"Bearer {AI_SERVER_TOKEN}"}, ANSWER_SECONDS)
            except (OSError, http.client.HTTPException) as error:
                if wait is None:
                    raise RuntimeError(f"the AI server did not answer after {len(WAITS) + 1} attempts ({error}); try again later or choose the local model") from error
                self.usage["retries"] += 1
                time.sleep(min(wait, max(0, self.deadline - time.monotonic())))
