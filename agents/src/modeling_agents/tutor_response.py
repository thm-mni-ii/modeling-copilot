from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, create_model

from .tutoring import TutoringConfig


def tutor_response_schema(
    tutoring: TutoringConfig,
) -> type[BaseModel]:
    actions = tuple(dict.fromkeys(tutoring.allowed_actions))
    action_type = Literal[actions]

    return create_model(
        "TutorResponse",
        __config__=ConfigDict(extra="forbid", str_strip_whitespace=True),
        action=(
            action_type,
            Field(
                description="The single teaching action selected for this turn."
            ),
        ),
        tutor_reply=(
            str,
            Field(
                min_length=1,
                max_length=4000,
                validation_alias=AliasChoices("tutor_reply", "student_message"),
                description=(
                    "The complete message spoken directly to the student. "
                    "Do not include action labels, internal analysis, "
                    "reasoning sections or instructions to another tutor."
                ),
            ),
        ),
        needs_more_context=(
            bool,
            Field(
                description=(
                    "Whether essential task or learning context is missing. "
                    "When true, ask a focused question in tutor_reply."
                ),
            ),
        ),
    )


def tutor_message_event(
    update: dict,
    tutoring: TutoringConfig,
) -> dict | None:
    from uuid import uuid4
    from langchain_core.messages import AIMessage

    raw = update.get("structured_response")
    if raw is None:
        return None

    if isinstance(raw, BaseModel):
        raw = raw.model_dump(mode="json")

    reply = tutor_response_schema(tutoring).model_validate(raw)

    message_id = next(
        (
            message.id
            for message in reversed(update.get("messages", []))
            if isinstance(message, AIMessage) and message.id
        ),
        None,
    )

    return {
        "id": message_id or str(uuid4()),
        "text": reply.tutor_reply,
        "action": reply.action,
        "needs_more_context": reply.needs_more_context,
    }
