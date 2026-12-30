"""Ask a language model of the AI server for JSON.

The server is shared. It gets one question at a time: this service handles requests one after another, asks the next
question only after the answer, and waits longer after every failure.
"""
import http.client
import json
import os
import time
import urllib.error
import urllib.request

AI_SERVER_URL = os.environ.get("AI_SERVER_URL", "").rstrip("/")
AI_SERVER_TOKEN = os.environ.get("AI_SERVER_TOKEN", "")
# A model is only loaded when somebody asks for it, which can take minutes; a question sent meanwhile fails or stays unanswered.
# An overloaded server also answers 400.
BUSY = (400, 408, 429, 500, 502, 503, 504)
WAITS = (10, 30, 60, 120)
# The longest answer takes about two minutes; a question can also get lost.
ANSWER_SECONDS = 150
# An answer that has not ended by then only repeats itself.
MAX_TOKENS = 16000
TEMPERATURE = 0.7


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
    """Questions of one request, with a common time limit and count of tokens."""

    def __init__(self, seed: int, seconds: float, models: list[str]):
        """`models` in the order in which they are tried; the next one only takes over if the one before does not answer."""
        if not (AI_SERVER_URL and AI_SERVER_TOKEN):
            raise RuntimeError("the AI server is not set up")
        if not models:
            raise RuntimeError("the AI server offers none of the chosen models at the moment")
        self.models = list(models)
        self.seed, self.deadline = seed, time.monotonic() + seconds
        self.usage = {"questions": 0, "inputTokens": 0, "outputTokens": 0, "seconds": 0.0, "slowestSeconds": 0.0, "retries": 0}

    @property
    def model(self) -> str:
        return self.models[0]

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
                "temperature": TEMPERATURE, "seed": seed, "max_tokens": MAX_TOKENS, "chat_template_kwargs": {"enable_thinking": False},
                "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": numbered(schema)}}}
        started = time.monotonic()
        answer = self._post_patiently(body)
        seconds = round(time.monotonic() - started, 1)
        self.usage["seconds"] = round(self.usage["seconds"] + seconds, 1)
        self.usage["slowestSeconds"] = max(self.usage["slowestSeconds"], seconds)
        self.usage["questions"] += 1
        self.usage["inputTokens"] += answer["usage"]["prompt_tokens"]
        self.usage["outputTokens"] += answer["usage"]["completion_tokens"]
        choice = answer["choices"][0]
        if choice["finish_reason"] != "stop":
            raise ValueError("the answer of the language model was cut off")
        return unnumbered(json.loads(choice["message"]["content"]))

    def _post(self, body: dict) -> dict:
        request = urllib.request.Request(f"{AI_SERVER_URL}/chat/completions", json.dumps(body | {"model": self.model}).encode(),
                                         {"Content-Type": "application/json", "Authorization": f"Bearer {AI_SERVER_TOKEN}"})
        with urllib.request.urlopen(request, timeout=min(self._left(), ANSWER_SECONDS)) as response:
            return json.load(response)

    def _left(self) -> float:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise RuntimeError("the time limit is reached; the AI server is busy or still loading the model, try again later")
        return left

    def _post_patiently(self, body: dict) -> dict:
        waits = iter(WAITS)
        while True:
            try:
                return self._post(body)
            except (OSError, http.client.HTTPException) as error:
                final = isinstance(error, urllib.error.HTTPError) and error.code not in BUSY
                wait = None if final else next(waits, None)
                if wait is None:
                    if len(self.models) == 1:
                        raise RuntimeError(f"the AI server did not answer with {self.model} ({error}); try again later") from error
                    self.models.pop(0)
                    waits = iter(WAITS)
                    continue
                self.usage["retries"] += 1
                # The same seed could run into the same endless answer.
                body = body | {"seed": body["seed"] + 1}
                time.sleep(min(wait, self._left()))
