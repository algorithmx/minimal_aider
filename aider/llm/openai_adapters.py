"""
Adapters for OpenAI SDK response objects.

Converts OpenAI chat completion objects (both streaming and non-streaming)
into the internal Adapter* dataclasses used by the rest of the codebase.
"""

from aider.llm.adapters import (
    AdapterChoice,
    AdapterCompletion,
    AdapterDelta,
    AdapterFunctionCall,
    AdapterMessage,
    AdapterStreamChoice,
    AdapterStreamChunk,
    AdapterToolCall,
    AdapterUsage,
)


def adapt_openai_response(completion):
    """Convert an OpenAI ChatCompletion into an AdapterCompletion."""
    choices = []
    for ch in (completion.choices or []):
        tc_list = None
        if ch.message and ch.message.tool_calls:
            tc_list = []
            for tc in ch.message.tool_calls:
                tc_list.append(AdapterToolCall(
                    id=tc.id,
                    type=tc.type or "function",
                    function=AdapterFunctionCall(
                        name=tc.function.name,
                        arguments=tc.function.arguments,
                    ),
                ))

        msg = AdapterMessage(
            content=ch.message.content if ch.message else None,
            tool_calls=tc_list,
        )
        choices.append(AdapterChoice(
            message=msg,
            finish_reason=ch.finish_reason,
        ))

    usage = None
    if completion.usage:
        usage = AdapterUsage(
            prompt_tokens=completion.usage.prompt_tokens,
            completion_tokens=completion.usage.completion_tokens,
        )

    return AdapterCompletion(choices=choices, usage=usage)


def adapt_openai_stream(chunks):
    """Convert an OpenAI streaming response into AdapterStreamChunks.

    Note: tool_calls in stream chunks are emitted as plain dicts (not
    AdapterToolCall dataclasses) because downstream build_tool_call_from_chunks()
    expects dict-shaped objects with .get("index"/"id"/"function") access.
    """
    for chunk in chunks:
        choices = []
        for ch in (chunk.choices or []):
            tc_list = None
            if ch.delta and ch.delta.tool_calls:
                tc_list = []
                for tc in ch.delta.tool_calls:
                    tc_list.append({
                        "index": tc.index,
                        "id": tc.id,
                        "type": tc.type or "function",
                        "function": {
                            "name": tc.function.name if tc.function else None,
                            "arguments": tc.function.arguments if tc.function else None,
                        },
                    })

            delta = AdapterDelta(
                content=ch.delta.content if ch.delta else None,
                tool_calls=tc_list,
            )
            choices.append(AdapterStreamChoice(
                delta=delta,
                finish_reason=ch.finish_reason,
            ))

        yield AdapterStreamChunk(choices=choices)
