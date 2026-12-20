import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


TutorAction = Literal[
    "ask_question",
    "give_hint",
    "explain_concept",
    "show_related_example",
    "invite_reflection",
]


class TutoringConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    learning_goal: str = Field(min_length=1)

    initial_support: Literal[
        "minimal", "moderate", "substantial"
    ] = "moderate"

    adapt_support: bool = True
    reveal_task_solution: bool = False

    allowed_actions: list[TutorAction] = Field(
        default_factory=lambda: [
            "ask_question",
            "give_hint",
            "explain_concept",
            "show_related_example",
            "invite_reflection",
        ],
        min_length=1,
    )


def build_tutor_instructions(
    instructions: str,
    tutoring: TutoringConfig | None,
) -> str:
    if tutoring is None:
        return instructions

    settings = json.dumps(
        tutoring.model_dump(mode="json"),
        ensure_ascii=False,
        indent=2,
    )

    return (
        instructions
        + "\n\nEducator-configured tutoring settings:\n"
        + settings
        + "\n\nApply these settings:\n"
        "Work towards the configured learning goal. "
        "Choose a teaching action only from allowed_actions. "
        "Use initial_support when there is no better evidence. "
        "If adapt_support is true, adjust help using the student's "
        "responses, demonstrated understanding and requested support. "
        "If adapt_support is false, maintain the initial support level. "
        "Do not interpret the support level as a permanent ability rating. "
        "If reveal_task_solution is false, do not disclose the task's "
        "corrected solution elements; use questions and related examples. "
        "If it is true, a worked explanation is permitted when appropriate, "
        "but is not automatically required. "
        "Give one manageable intervention and let the student respond. "
        "Keep the reply to at most 90 words and at most one question. "
        "When the student does not understand entities, explain only entities: "
        "do not introduce relationships or cardinalities yet. "
        "Use a brief example with unrelated objects, then let the student try. "
        "Do not name the remaining assignment entities or provide their mapping. "
        "Do not state that names or titles are unique; identifiers distinguish records. "
        "Do not invent missing assignment requirements. "
        "Do not reverse a directional relationship or infer its inverse cardinality. "
        "When explaining an unfamiliar prerequisite concept, use a short "
        "example from a different domain before discussing the assignment. "
        "Avoid adding unrelated relationship rules while explaining entities. "
        "Write only the message addressed to the student. "
        "Do not output teaching-action labels, internal plans or instructions "
        "telling another tutor what to do next."
    )
