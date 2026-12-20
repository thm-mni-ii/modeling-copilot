from langchain_core.messages import AIMessage, ToolMessage

from ..tutor_response import tutor_message_event


async def publish_tutor_output(runtime, run_id: str, part: dict):
    if part["type"] == "messages":
        # Do not stream unfinished JSON into the student's chat.
        return False

    if part["type"] != "updates":
        return None

    governed = bool(runtime.definition.policy or runtime.definition.subagents or runtime.definition.memory)
    published = False

    for update in part["data"].values():
        if not isinstance(update, dict):
            continue

        event = tutor_message_event(update, runtime.definition.tutoring)
        if event is not None and not (runtime.definition.policy or runtime.definition.subagents or runtime.definition.memory):
            await runtime.emit("message", {"run_id": run_id, **event})
            published = True

        for message in update.get("messages", []):
            if isinstance(message, AIMessage):
                for call in message.tool_calls:
                    if call["name"] == "TutorResponse":
                        continue
                    await runtime.emit(
                        "tool_call",
                        {
                            "run_id": run_id,
                            "id": call["id"],
                            "name": call["name"],
                            "args": {} if governed else call["args"],
                        },
                    )
            elif isinstance(message, ToolMessage):
                if message.name == "TutorResponse":
                    continue
                await runtime.emit(
                    "tool_result",
                    {
                        "run_id": run_id,
                        "tool_call_id": message.tool_call_id,
                        "name": message.name,
                        "content": "Internal tool completed; details are restricted to the educator runtime." if governed else message.content,
                    },
                )

    return published
