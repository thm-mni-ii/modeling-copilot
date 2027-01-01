"""Standard middleware of LangChain and Deep Agents that a definition can use.

Not offered on purpose: shell and file search (they would reach the pod), provider tool search (Anthropic and OpenAI
only), auto mode and model router (they need a decision model that no configured server offers). Call limits, context
statistics and approvals are part of every agent, see `builder.py`.
"""

import warnings
from collections.abc import Callable
from typing import Any, Literal

from deepagents import RubricMiddleware
from langchain.agents.middleware import (
    BM25ToolRetriever,
    ClearToolUsesEdit,
    ContextEditingMiddleware,
    LLMToolEmulator,
    LLMToolSelectorMiddleware,
    ModelCallLimitMiddleware,
    ModelFallbackMiddleware,
    ModelRetryMiddleware,
    PIIMiddleware,
    SummarizationMiddleware,
    TodoListMiddleware,
    ToolCallLimitMiddleware,
    ToolErrorMiddleware,
    ToolRetryMiddleware,
    ToolSearchMiddleware,
)
from langchain_core._api import LangChainBetaWarning
from langgraph.config import get_stream_writer
from pydantic import Field, model_validator

from ..registry import BuildContext, Component, Config, Registry, add

MIDDLEWARE: Registry = {}
MODEL = {"options": "models"}
TOOLS = {"options": "tools"}


def middleware(name: str, title: str, summary: str, config: type[Config] = Config, *, multiple: bool = False) -> Callable:
    """Decorator for a function `(config, context) -> AgentMiddleware`."""

    def register(create: Callable[[Any, BuildContext], Any]) -> Callable:
        add(MIDDLEWARE, Component(name, title, summary, create, config, multiple=multiple))
        return create

    return register


@middleware("todo_list", "Aufgabenliste", "Der Agent plant seine Schritte und hakt sie ab")
def _todo_list(config: Config, context: BuildContext):
    return TodoListMiddleware()


class Summarization(Config):
    fraction: float | None = Field(default=0.8, gt=0, le=1, title="Ab Anteil des Kontextfensters", description="0,8 bedeutet 80 %")
    tokens: int | None = Field(default=None, ge=500, title="Ab Token")
    messages: int | None = Field(default=None, ge=2, title="Ab Nachrichten")
    keep_messages: int = Field(default=20, ge=1, le=200, title="So viele letzte Nachrichten bleiben unverändert")
    model: str | None = Field(default=None, title="Modell für die Zusammenfassung", json_schema_extra=MODEL)

    @model_validator(mode="after")
    def needs_trigger(self) -> "Summarization":
        if self.fraction is None and self.tokens is None and self.messages is None:
            raise ValueError("needs at least one threshold")
        return self


@middleware("summarization", "Verlauf zusammenfassen", "Kürzt lange Gespräche. Ohne Eintrag gilt: ab 80 % des Kontextfensters", Summarization)
def _summarization(config: Summarization, context: BuildContext):
    trigger = [(kind, value) for kind in ("fraction", "tokens", "messages") if (value := getattr(config, kind)) is not None]
    return SummarizationMiddleware(context.model(config.model), trigger=trigger, keep=("messages", config.keep_messages))


class ContextEditing(Config):
    trigger: int = Field(default=10_000, ge=500, title="Ab Token")
    keep: int = Field(default=3, ge=0, le=50, title="So viele letzte Ergebnisse bleiben")
    clear_at_least: int = Field(default=0, ge=0, title="Mindestens so viele Token freigeben")
    clear_tool_inputs: bool = Field(default=False, title="Auch die Argumente der Aufrufe entfernen")
    exclude_tools: list[str] = Field(default_factory=list, title="Nie entfernen", json_schema_extra=TOOLS)


@middleware("context_editing", "Alte Werkzeugergebnisse entfernen", "Gibt Platz im Kontext frei, ohne das Gespräch zu kürzen", ContextEditing)
def _context_editing(config: ContextEditing, context: BuildContext):
    return ContextEditingMiddleware(edits=[ClearToolUsesEdit(**config.model_dump())])


class Retry(Config):
    max_retries: int = Field(default=2, ge=0, le=10, title="Wiederholungen")
    initial_delay: float = Field(default=1, ge=0, le=60, title="Erste Wartezeit in Sekunden")
    backoff_factor: float = Field(default=2, ge=0, le=10, title="Faktor für jede weitere Wartezeit")
    max_delay: float = Field(default=60, ge=0, le=600, title="Längste Wartezeit in Sekunden")
    jitter: bool = Field(default=True, title="Wartezeit leicht variieren")
    on_failure: Literal["continue", "error"] = Field(
        default="continue", title="Wenn alle Versuche scheitern", json_schema_extra={"labels": ["Fehler an das Modell melden", "Lauf beenden"]}
    )


class ToolRetry(Retry):
    tools: list[str] | None = Field(default=None, title="Nur für diese Werkzeuge", json_schema_extra=TOOLS)


@middleware("model_retry", "Modellaufruf wiederholen", "Neuer Versuch nach einem Fehler des Modellservers", Retry)
def _model_retry(config: Retry, context: BuildContext):
    return ModelRetryMiddleware(**config.model_dump())


@middleware("tool_retry", "Werkzeugaufruf wiederholen", "Neuer Versuch nach einem Fehler des Werkzeugs", ToolRetry)
def _tool_retry(config: ToolRetry, context: BuildContext):
    return ToolRetryMiddleware(**config.model_dump())


class ToolErrors(Config):
    message: str = Field(default="The tool failed. Check the arguments or continue without it.", max_length=1000, title="Text an das Modell", json_schema_extra={"multiline": True})
    include_error: bool = Field(default=True, title="Fehlermeldung anhängen")


@middleware("tool_errors", "Werkzeugfehler melden", "Das Modell erfährt den Fehler und kann reagieren. Ohne Eintrag beendet er den Lauf", ToolErrors)
def _tool_errors(config: ToolErrors, context: BuildContext):
    def on_error(error: Exception, request: Any) -> str:
        return f"{config.message}\n{type(error).__name__}: {error}" if config.include_error else config.message

    return ToolErrorMiddleware(on_error)


class Fallback(Config):
    models: list[str] = Field(default_factory=list, min_length=1, max_length=5, title="Ersatzmodelle in dieser Reihenfolge", json_schema_extra=MODEL)


@middleware("model_fallback", "Ersatzmodell", "Wechselt das Modell, wenn ein Aufruf scheitert", Fallback)
def _model_fallback(config: Fallback, context: BuildContext):
    return ModelFallbackMiddleware(*(context.model(model, visible=True) for model in config.models))


class ToolLimit(Config):
    tool_name: str = Field(default="", min_length=1, title="Werkzeug", json_schema_extra=TOOLS)
    run_limit: int | None = Field(default=1, ge=1, title="Aufrufe je Lauf")
    thread_limit: int | None = Field(default=None, ge=1, title="Aufrufe je Sitzung")
    exit_behavior: Literal["continue", "error", "end"] = Field(
        default="continue", title="Danach", json_schema_extra={"labels": ["Ohne das Werkzeug weiterarbeiten", "Lauf mit Fehler beenden", "Lauf beenden"]}
    )

    @model_validator(mode="after")
    def needs_limit(self) -> "ToolLimit":
        if self.run_limit is None and self.thread_limit is None:
            raise ValueError("needs at least one limit")
        return self


@middleware("tool_limit", "Werkzeug begrenzen", "Eigene Grenze für ein einzelnes Werkzeug", ToolLimit, multiple=True)
def _tool_limit(config: ToolLimit, context: BuildContext):
    return ToolCallLimitMiddleware(**config.model_dump())


class Pii(Config):
    pii_type: Literal["email", "credit_card", "ip", "mac_address", "url"] = Field(
        default="email", title="Art", json_schema_extra={"labels": ["E-Mail-Adresse", "Kreditkarte", "IP-Adresse", "MAC-Adresse", "Internetadresse"]}
    )
    strategy: Literal["redact", "mask", "hash", "block"] = Field(
        default="redact", title="Behandlung", json_schema_extra={"labels": ["Ersetzen", "Teilweise verdecken", "Durch Prüfwert ersetzen", "Lauf beenden"]}
    )
    apply_to_input: bool = Field(default=True, title="In Nachrichten der Nutzenden")
    apply_to_output: bool = Field(default=False, title="In Antworten des Modells")
    apply_to_tool_results: bool = Field(default=False, title="In Ergebnissen von Werkzeugen")


@middleware("pii", "Personenbezogene Daten schützen", "Erkennt Muster wie E-Mail-Adressen, bevor das Modell sie sieht", Pii, multiple=True)
def _pii(config: Pii, context: BuildContext):
    return PIIMiddleware(**config.model_dump())


class ToolSelection(Config):
    max_tools: int | None = Field(default=5, ge=1, title="Höchstens so viele Werkzeuge")
    always_include: list[str] = Field(default_factory=list, title="Immer anbieten", json_schema_extra=TOOLS)
    model: str | None = Field(default=None, title="Modell für die Auswahl", json_schema_extra=MODEL)


@middleware("tool_selection", "Werkzeuge vorauswählen", "Ein zusätzlicher Modellaufruf wählt passende Werkzeuge aus", ToolSelection)
def _tool_selection(config: ToolSelection, context: BuildContext):
    return LLMToolSelectorMiddleware(model=context.model(config.model), max_tools=config.max_tools, always_include=config.always_include, on_parsing_failure="all")


class ToolSearch(Config):
    results: int = Field(default=5, ge=1, le=20, title="Treffer je Suche")
    searchable_tools: list[str] | None = Field(default=None, title="Nur diese Werkzeuge verbergen", json_schema_extra=TOOLS)


@middleware("tool_search", "Werkzeuge suchen", "Verbirgt Werkzeuge, bis der Agent sie sucht. Hilft bei sehr vielen Werkzeugen", ToolSearch)
def _tool_search(config: ToolSearch, context: BuildContext):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LangChainBetaWarning)
        return ToolSearchMiddleware(retriever=BM25ToolRetriever(k=config.results), searchable_tools=config.searchable_tools)


class ToolEmulation(Config):
    tools: list[str] | None = Field(default=None, title="Nur diese Werkzeuge", json_schema_extra=TOOLS)
    model: str | None = Field(default=None, title="Modell für die Ergebnisse", json_schema_extra=MODEL)


@middleware("tool_emulation", "Werkzeuge simulieren", "Nur zum Testen: Ein Modell erfindet die Ergebnisse, kein Werkzeug läuft", ToolEmulation)
def _tool_emulation(config: ToolEmulation, context: BuildContext):
    return LLMToolEmulator(tools=config.tools, model=context.model(config.model))


class Rubric(Config):
    rubric: str = Field(default="", min_length=1, max_length=10_000, title="Kriterien", description="Ein Kriterium je Zeile", json_schema_extra={"multiline": True})
    max_iterations: int = Field(default=2, ge=1, le=5, title="Höchstens so viele Prüfungen")
    model: str | None = Field(default=None, title="Modell für die Prüfung", json_schema_extra=MODEL)


class _FixedRubric(RubricMiddleware):
    """The library expects the rubric in the input of each run; here it belongs to the definition."""

    def __init__(self, rubric: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._text = rubric

    def before_agent(self, state, runtime):
        return {"rubric": self._text, **(super().before_agent({**state, "rubric": self._text}, runtime) or {})}

    async def abefore_agent(self, state, runtime):
        return {"rubric": self._text, **(await super().abefore_agent({**state, "rubric": self._text}, runtime) or {})}


@middleware("rubric", "Antwort selbst prüfen", "Ein Modell prüft jede Antwort anhand von Kriterien und verlangt Nachbesserung. Braucht ein starkes Modell; verworfene Fassungen bleiben sichtbar", Rubric)
def _rubric(config: Rubric, context: BuildContext):
    # A model that never returns a verdict would otherwise be asked again without end.
    limit = ModelCallLimitMiddleware(run_limit=4)
    return _FixedRubric(
        config.rubric,
        model=context.model(config.model),
        max_iterations=config.max_iterations,
        grader_middleware=[limit],
        # Without this, a verdict that ends the check early would stay unnoticed.
        on_evaluation=lambda entry: get_stream_writer()({"type": "evaluation", "result": entry["result"], "explanation": entry["explanation"]}),
    )
