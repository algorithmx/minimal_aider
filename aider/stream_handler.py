"""
Stream output handling from LLM responses.

Extracted from Coder to isolate streaming and non-streaming output responsibilities.
"""

from aider.llm_client import (
    AdapterDelta,
    AdapterStreamChunk,
    AdapterStreamChoice,
)
from aider.utils import format_content
from rich.live import Live
from rich.text import Text
from aider.ui.console import console
from aider.ui.markdown import Markdown


class StreamHandler:
    """Handles streaming and non-streaming LLM output."""

    def __init__(self, io):
        self.io = io

    def send(self, coder, messages, model=None, functions=None):
        """Send messages to LLM and stream response."""
        runtime = coder.__dict__.get("runtime")
        if not model:
            model = coder.main_model

        if runtime is not None:
            runtime.reset_response_state()
        else:
            coder.partial_response_content = ""
            coder.partial_response_tool_call = []

        self.io.log_llm_history("TO LLM", str(messages))

        # Log messages being sent to LLM
        self.io.log_debug("to_llm", "messages", messages)

        # Count input tokens before sending
        try:
            sent_tokens = model.token_count(messages)
        except Exception as e:
            sent_tokens = 0
            self.io.tool_warning(f"Could not count input tokens: {e}")

        # Step 1: Print sent tokens immediately
        self.io.llm_request(sent_tokens)

        # Step 2: Print waiting status
        self.io.llm_waiting()

        completion = None
        received_tokens = 0
        stream_completed = False

        # Get provider-appropriate exception handler
        api_ex = model._get_exceptions()

        try:
            tool_list = coder.get_tool_list()

            hash_object, completion = model.send_completion(
                messages,
                functions,
                coder.stream,
                None,
                tools=tool_list,
            )

            if coder.stream:
                received_tokens = yield from self.show_send_output_stream(coder, completion)
                stream_completed = True
            else:
                received_tokens = self.show_send_output(coder, completion)
                stream_completed = True

        except api_ex.exceptions_tuple():
            # Report received tokens even on exception
            partial_content = runtime.partial_response_content if runtime is not None else coder.partial_response_content
            if received_tokens == 0 and partial_content:
                received_tokens = model.token_count(partial_content)
            self.io.llm_response(received_tokens)
            raise
        except KeyboardInterrupt as kbi:
            # Report received tokens even on interrupt
            partial_content = runtime.partial_response_content if runtime is not None else coder.partial_response_content
            if received_tokens == 0 and partial_content:
                received_tokens = model.token_count(partial_content)
            self.io.llm_response(received_tokens)
            raise kbi
        except Exception as e:
            # Report received tokens on any other error
            partial_content = runtime.partial_response_content if runtime is not None else coder.partial_response_content
            if received_tokens == 0 and partial_content:
                received_tokens = model.token_count(partial_content)
            self.io.llm_response(received_tokens)
            self.io.stream_error(str(e))
            raise
        finally:
            partial_content = runtime.partial_response_content if runtime is not None else coder.partial_response_content
            partial_tool_calls = runtime.partial_response_tool_call if runtime is not None else coder.partial_response_tool_call
            self.io.log_llm_history(
                "LLM RESPONSE",
                format_content("ASSISTANT", partial_content),
            )

            if partial_content:
                self.io.ai_output(partial_content)

            # Report received tokens after response is complete
            if stream_completed:
                if received_tokens == 0 and partial_content:
                    received_tokens = model.token_count(partial_content)

                # Check for implicit failures
                if received_tokens == 0 and not partial_content and not partial_tool_calls:
                    self.io.llm_empty_response()

                self.io.llm_response(received_tokens)

            # Log LLM response
            tool_calls_data = []
            if partial_tool_calls:
                # Extract tool call info from chunks
                for chunk in partial_tool_calls:
                    if chunk.choices and chunk.choices[0].delta.tool_calls:
                        for tc in chunk.choices[0].delta.tool_calls:
                            tool_calls_data.append(tc)

            self.io.log_debug("from_llm", "response", {
                "content": partial_content,
                "tool_calls": tool_calls_data,
                "received_tokens": received_tokens,
                "stream_completed": stream_completed
            })

    def show_send_output_stream(self, coder, completion):
        """Stream output from LLM with Rich Live plain text, then render final Markdown.

        Returns the estimated token count of received content.
        """
        runtime = coder.__dict__.get("runtime")
        in_thinking = False
        received_chars = 0

        try:
            # Live with transient=True: streaming text is cleared when Live stops,
            # then ai_output() renders the final Markdown cleanly below it.
            with Live("", console=console, transient=True, vertical_overflow="visible") as live:
                for chunk in completion:
                    if chunk.choices:
                        delta = chunk.choices[0].delta
                        finish_reason = chunk.choices[0].finish_reason

                        # Handle thinking/reasoning content (hidden from output)
                        if hasattr(delta, 'reasoning_content') and delta.reasoning_content:
                            if not in_thinking:
                                in_thinking = True
                                self.io.llm_thinking()
                            # Skip printing reasoning_content

                        if delta.content:
                            if in_thinking:
                                in_thinking = False
                                self.io.llm_thinking_complete()
                            if runtime is not None:
                                runtime.append_response_chunk(delta.content)
                                current_content = runtime.partial_response_content
                            else:
                                coder.multi_response_content += delta.content
                                coder.partial_response_content = coder.multi_response_content
                                current_content = coder.partial_response_content
                            received_chars += len(delta.content)
                            live.update(Text(current_content))

                        if delta.tool_calls:
                            if runtime is not None:
                                runtime.append_partial_tool_call(chunk)
                            else:
                                coder.partial_response_tool_call.append(chunk)

                        if finish_reason:
                            return received_chars // 4 if received_chars > 0 else 0

                    yield chunk

                # Stream ended without a finish_reason - this is an implicit failure
                if received_chars > 0:
                    self.io.llm_stream_incomplete()

                return received_chars // 4 if received_chars > 0 else 0
        except Exception as e:
            self.io.stream_error(f"Stream broken: {e}")
            return received_chars // 4 if received_chars > 0 else 0

    def show_send_output(self, coder, completion):
        """Handle non-streaming output.

        Returns the estimated token count of received content.
        """
        runtime = coder.__dict__.get("runtime")
        received_chars = 0
        if completion.choices:
            message = completion.choices[0].message
            if message.content:
                if runtime is not None:
                    runtime.set_partial_response_content(message.content)
                else:
                    coder.partial_response_content = message.content
                received_chars = len(message.content)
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
                    # Count tool call arguments toward received tokens
                    received_chars += len(tc.function.arguments) if tc.function.arguments else 0
                chunks = [
                    AdapterStreamChunk(
                        choices=[
                            AdapterStreamChoice(
                                delta=AdapterDelta(tool_calls=tool_call_dicts)
                            )
                        ]
                    )
                ]
                if runtime is not None:
                    runtime.set_partial_tool_calls(chunks)
                else:
                    coder.partial_response_tool_call = chunks

        # Return token estimate (~4 chars per token)
        return received_chars // 4 if received_chars > 0 else 0
