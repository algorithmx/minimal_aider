"""
Stream output handling from LLM responses.

Extracted from Coder to isolate streaming and non-streaming output responsibilities.
"""

from aider.llm_client import (
    AdapterDelta,
    AdapterStreamChunk,
    AdapterStreamChoice,
    AnthropicExceptions,
)
from aider.utils import format_content


class StreamHandler:
    """Handles streaming and non-streaming LLM output."""

    def __init__(self, io):
        self.io = io

    def send(self, coder, messages, model=None, functions=None):
        """Send messages to LLM and stream response."""
        if not model:
            model = coder.main_model

        coder.partial_response_content = ""
        coder.partial_response_tool_call = []

        self.io.log_llm_history("TO LLM", str(messages))

        completion = None

        try:
            tool_list = coder.get_tool_list()

            hash_object, completion = model.send_completion(
                messages,
                functions,
                coder.stream,
                coder.temperature,
                tools=tool_list,
            )

            if coder.stream:
                yield from self.show_send_output_stream(coder, completion)
            else:
                self.show_send_output(coder, completion)

        except AnthropicExceptions().exceptions_tuple():
            raise
        except KeyboardInterrupt as kbi:
            raise kbi
        finally:
            self.io.log_llm_history(
                "LLM RESPONSE",
                format_content("ASSISTANT", coder.partial_response_content),
            )

            if coder.partial_response_content:
                self.io.ai_output(coder.partial_response_content)

    def show_send_output_stream(self, coder, completion):
        """Stream output from LLM with support for thinking content."""
        in_thinking = False

        for chunk in completion:
            if chunk.choices:
                delta = chunk.choices[0].delta
                finish_reason = chunk.choices[0].finish_reason

                # Handle thinking/reasoning content (hidden from output)
                if hasattr(delta, 'reasoning_content') and delta.reasoning_content:
                    if not in_thinking:
                        in_thinking = True
                    # Skip printing reasoning_content

                if delta.content:
                    if in_thinking:
                        in_thinking = False
                    coder.multi_response_content += delta.content
                    coder.partial_response_content = coder.multi_response_content
                    print(delta.content, end="", flush=True)

                if delta.tool_calls:
                    coder.partial_response_tool_call.append(chunk)

                if finish_reason:
                    print()  # New line after streaming
                    return

            yield chunk

    def show_send_output(self, coder, completion):
        """Handle non-streaming output."""
        if completion.choices:
            message = completion.choices[0].message
            if message.content:
                coder.partial_response_content = message.content
                print(message.content)
            if message.tool_calls:
                # Convert AdapterToolCall objects to dicts for build_tool_call_from_chunks
                tool_call_dicts = []
                for i, tc in enumerate(message.tool_calls):
                    tool_call_dicts.append({
                        "index": i,
                        "id": tc.id,
                        "type": tc.type,
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        }
                    })
                coder.partial_response_tool_call = [
                    AdapterStreamChunk(
                        choices=[
                            AdapterStreamChoice(
                                delta=AdapterDelta(tool_calls=tool_call_dicts)
                            )
                        ]
                    )
                ]
