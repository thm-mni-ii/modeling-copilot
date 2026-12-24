"""Ask the local language model for column types; no name rules, no network access."""
import json
import math
import os
import re
import subprocess
import time
import urllib.error
import urllib.request

# The wording that was measured; main.py translates text and timestamp into the types of the schema.
TYPES = ("text", "integer", "decimal", "boolean", "date", "time", "timestamp")
MODEL = {"name": "ggml-org/gemma-4-E2B-it-GGUF", "revision": "2a8538c2e2d4687953a86c422c7c623cfd022880", "file": "gemma-4-E2B-it-Q4_0.gguf"}
MODEL_PATH = os.environ.get("TYPE_MODEL_PATH", "/models/model.gguf")
URL = "http://127.0.0.1:8099"
START_SECONDS = 150
# Chosen on separate practice columns: below it, 12 of 16 wrong answers were found among 585 other columns.
# It is no hit rate; most answers below it are right as well.
CHECK_BELOW = 0.9
# Measured wording. A longer guideline with examples was better on practice columns only, see README.
INSTRUCTION = """You choose the SQL data type of each column in a relational schema. Column names may be German or English. \
Think of the values a real database would store in the column.
text: words and codes, also digits that are not one number or may start with zero
integer: whole numbers, counts, identifying numbers
decimal: money, measurements, rates
boolean: a statement that is true or false
date: a calendar day
time: a time of day
timestamp: a day with a time of day"""
# Asked for a length directly, the model guesses; the lengths of values it writes itself were right far more often.
EXAMPLES = """You fill a database with test data. Column names may be German or English. For each column write three different \
realistic values, as they would really be stored, as different from each other as valid values can be."""
MAX_EXAMPLE = 40
ANSWER = re.compile(r':\s*"(' + "|".join(TYPES) + r')"\s*[,}]')

_server: subprocess.Popen | None = None


def start() -> None:
    """Start the model once and wait until it answers; restart it if it has ended."""
    global _server
    if _server is not None and _server.poll() is None:
        return
    threads = os.environ.get("TYPE_MODEL_THREADS", "2")
    _server = subprocess.Popen(
        ["/app/llama-server", "-m", MODEL_PATH, "-c", "4096", "-t", threads, "-np", "1", "--jinja",
         "--host", "127.0.0.1", "--port", URL.rsplit(":", 1)[1], "--offline"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        if _server.poll() is not None:
            raise RuntimeError(f"the language model ended with exit code {_server.returncode}")
        try:
            with urllib.request.urlopen(f"{URL}/health", timeout=2):
                return
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(1)
    raise RuntimeError("the language model did not become ready")


def complete(instruction: str, table: str, columns: list[str], value: dict) -> tuple[dict, list[dict]]:
    """Answer with one value per column and the tokens of the answer; the server only allows this format."""
    schema = {"type": "object", "properties": {column: value for column in columns},
              "required": columns, "additionalProperties": False}
    question = f"Table: {table}\nColumns:\n" + "\n".join(f"- {column}" for column in columns)
    body = {"messages": [{"role": "system", "content": instruction}, {"role": "user", "content": question}],
            "temperature": 0, "max_tokens": 3000, "logprobs": True, "top_logprobs": 1,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "types", "schema": schema}}}
    request = urllib.request.Request(f"{URL}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=120) as response:
        choice = json.load(response)["choices"][0]
    answer = json.loads(choice["message"]["content"])
    if set(answer) != set(columns):
        raise ValueError("the language model did not answer for every column")
    return answer, choice["logprobs"]["content"]


def ask(table: str, columns: list[str]) -> list[tuple[str, float]]:
    """Type and probability per column."""
    answer, tokens = complete(INSTRUCTION, table, columns, {"enum": list(TYPES)})
    probabilities = dict(zip(answer, answer_probabilities(tokens, len(columns))))
    return [(answer[column], probabilities[column]) for column in columns]


def fixed_lengths(table: str, columns: list[str]) -> list[int | None]:
    """Common length of three example values per column, None if they differ."""
    value = {"type": "array", "items": {"type": "string", "maxLength": MAX_EXAMPLE}, "minItems": 3, "maxItems": 3}
    answer, _tokens = complete(EXAMPLES, table, columns, value)
    result = []
    for column in columns:
        lengths = {len(example) for example in answer[column]}
        # Examples as long as allowed were probably cut; three equal ones say nothing about the length.
        fixed = len(lengths) == 1 and len(set(answer[column])) > 1 and 0 < min(lengths) < MAX_EXAMPLE
        result.append(min(lengths) if fixed else None)
    return result


def answer_probabilities(tokens: list[dict], expected: int) -> list[float]:
    """Product of the token probabilities of each answered type, in answer order."""
    text, spans = "", []
    for token in tokens:
        spans.append((len(text), len(text) + len(token["token"]), token["logprob"]))
        text += token["token"]
    found = [math.exp(sum(logprob for start, end, logprob in spans if end > match.start(1) and start < match.end(1)))
             for match in ANSWER.finditer(text)]
    # An answer that cannot be located counts as unsure.
    return found if len(found) == expected else [0.0] * expected
