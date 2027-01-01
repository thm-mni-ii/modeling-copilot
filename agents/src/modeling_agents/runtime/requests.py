"""Client messages, and the mapping between LangGraph interrupts and the questions and approvals a client sees."""

from typing import Annotated, Any, Literal

from langgraph.types import Command, Interrupt
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter

from ..context import RunContext
from ..definitions import Decision
from ..tools import ASK_USER

UserText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Answer(Strict):
    """Questions need `text`. Approvals need an allowed `decision`: `edit` takes `args`, `respond` takes `text`, `reject`
    an optional reason in `text`."""

    decision: Decision | None = None
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)] = ""
    args: dict[str, Any] | None = None


class MessageData(Strict):
    text: UserText
    context: RunContext = Field(default_factory=RunContext)


class ResumeData(Strict):
    answers: list[Answer] = Field(min_length=1, max_length=50)
    context: RunContext = Field(default_factory=RunContext)


class ClientMessage(Strict):
    type: Literal["message"]
    data: MessageData


class ClientResume(Strict):
    type: Literal["resume"]
    data: ResumeData


class ClientSignal(BaseModel):
    type: Literal["cancel", "ping"]


CLIENT_MESSAGE: TypeAdapter = TypeAdapter(
    Annotated[ClientMessage | ClientResume | ClientSignal, Field(discriminator="type")]
)


def open_requests(interrupts: tuple[Interrupt, ...]) -> list[dict[str, Any]]:
    """Flat list: one interrupt of the approval middleware can hold several tool calls."""
    requests = []
    for entry in interrupts:
        value = entry.value
        if "action_requests" not in value:  # input node of a flow
            requests.append({"interrupt_id": entry.id, "kind": "question", "text": value["question"], "tool": None})
            continue
        allowed = {config["action_name"]: config["allowed_decisions"] for config in value["review_configs"]}
        for action in value["action_requests"]:
            if action["name"] == ASK_USER:
                text = str(action["args"].get("question", ""))
                requests.append({"interrupt_id": entry.id, "kind": "question", "text": text, "tool": ASK_USER})
            else:
                request = {"interrupt_id": entry.id, "kind": "approval", "tool": action["name"], "args": action["args"]}
                requests.append({**request, "text": action.get("description", ""), "decisions": allowed[action["name"]]})
    return requests


def resume_command(requests: list[dict[str, Any]], answers: list[Answer]) -> Command:
    if len(answers) != len(requests):
        raise ValueError("Every open request needs exactly one answer")
    resume: dict[str, Any] = {}
    for request, answer in zip(requests, answers, strict=True):
        if request["kind"] == "question":
            if not answer.text:
                raise ValueError("A question needs a text answer")
            if request["tool"] is None:
                resume[request["interrupt_id"]] = answer.text
                continue
            decision = {"type": "respond", "message": answer.text}
        elif answer.decision not in request["decisions"]:
            raise ValueError("An approval needs an allowed decision")
        elif answer.decision == "edit":
            if answer.args is None:
                raise ValueError("An edit needs the new arguments")
            decision = {"type": "edit", "edited_action": {"name": request["tool"], "args": answer.args}}
        elif answer.decision == "respond":
            if not answer.text:
                raise ValueError("A response needs a text")
            decision = {"type": "respond", "message": answer.text}
        else:
            decision = {"type": answer.decision, **({"message": answer.text} if answer.decision == "reject" and answer.text else {})}
        resume.setdefault(request["interrupt_id"], {"decisions": []})["decisions"].append(decision)
    return Command(resume=resume)
