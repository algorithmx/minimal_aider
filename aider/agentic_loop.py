"""
Agentic loop orchestration.

Extracted from Coder to isolate the main message-sending and tool-call loop.
"""

import time
import traceback

from aider.llm_client import (
    RETRY_TIMEOUT,
    AnthropicExceptions,
    build_tool_call_from_chunks,
)
from aider.prompts import Prompts


class FinishReasonLength(Exception):
    pass


class AgenticLoop:
    """Orchestrates the send-message / tool-call loop."""

    def __init__(self, stream_handler, tool_processor, message_builder, io):
        self.stream_handler = stream_handler
        self.tool_processor = tool_processor
        self.message_builder = message_builder
        self.io = io

    def run(self, coder, inp):
        """Main message sending logic (the agentic loop)."""
        coder.cur_messages += [{"role": "user", "content": inp}]

        # Main agentic loop - continues until no more tool calls
        loop_iteration = 0
        while True:
            loop_iteration += 1
            chunks = coder.format_messages()
            messages = chunks.all_messages()

            if not coder.check_tokens(messages):
                return

            if coder.verbose:
                from aider.utils import show_messages

                show_messages(messages)

            coder.multi_response_content = ""

            retry_delay = 0.125
            api_ex = AnthropicExceptions()
            exhausted = False
            interrupted = False

            try:
                while True:
                    try:
                        yield from coder.send(messages)
                        break
                    except api_ex.exceptions_tuple() as err:
                        ex_info = api_ex.get_ex_info(err)

                        if ex_info.name == "ContextWindowExceededError":
                            exhausted = True
                            # Report context window exceeded
                            self.io.token_limit_hit("context_window", coder.main_model.token_count(messages) if hasattr(coder.main_model, 'token_count') else 0)
                            break

                        should_retry = ex_info.retry
                        if should_retry:
                            retry_delay *= 2
                            if retry_delay > RETRY_TIMEOUT:
                                should_retry = False

                        if not should_retry:
                            # Report retry exhausted
                            self.io.retry_exhausted(str(err))
                            if ex_info.description:
                                self.io.tool_error(ex_info.description)
                            break

                        # Report API error with retry
                        self.io.api_error(str(err), will_retry=True, delay=retry_delay)
                        if ex_info.description:
                            self.io.tool_warning(ex_info.description)
                        time.sleep(retry_delay)
                        continue

                    except KeyboardInterrupt:
                        interrupted = True
                        break

                    except FinishReasonLength:
                        # Output limit hit
                        self.io.token_limit_hit("output_limit")
                        if not coder.main_model.info.get("supports_assistant_prefill"):
                            exhausted = True
                            break

                        coder.multi_response_content = coder.get_multi_response_content_in_progress()

                        if messages[-1]["role"] == "assistant":
                            messages[-1]["content"] = coder.multi_response_content
                        else:
                            p = Prompts.get()
                            messages.append(
                                dict(role="assistant", content=coder.multi_response_content, prefix=True)
                            )

                    except Exception as err:
                        lines = traceback.format_exception(type(err), err, err.__traceback__)
                        self.io.tool_warning("".join(lines))
                        self.io.tool_error(str(err))
                        # Report as implicit failure if not already reported
                        self.io.retry_exhausted(f"Unexpected error: {err}")
                        return
            finally:
                coder.partial_response_content = coder.get_multi_response_content_in_progress(True)
                coder.multi_response_content = ""

            self.io.tool_output()
            coder.add_assistant_reply_to_cur_messages()

            if exhausted:
                coder.show_exhausted_error()
                return

            if interrupted:
                p = Prompts.get()
                if coder.cur_messages and coder.cur_messages[-1]["role"] == "user":
                    coder.cur_messages[-1]["content"] += "\n" + p.messages.keyboard_interrupt
                else:
                    coder.cur_messages += [{"role": "user", "content": p.messages.keyboard_interrupt}]
                coder.cur_messages += [
                    {"role": "assistant", "content": p.messages.interrupted_reply}
                ]
                return

            # Process tool calls
            tool_call_response = build_tool_call_from_chunks(coder.partial_response_tool_call)

            # Check tool call limit before processing
            if coder.num_tool_calls >= coder.max_tool_calls:
                p = Prompts.get()
                self.io.tool_warning(p.errors.max_tool_calls.format(max=coder.max_tool_calls))
                coder.num_tool_calls = 0
                break  # Exit the tool call loop
            
            # Process tool calls and check result
            tool_result = coder.process_tool_calls(tool_call_response)
            if tool_result:
                # process_tool_calls already incremented num_tool_calls
                # Continue the conversation after tool calls - loop back
                continue
            else:
                # Check if we had tool calls before resetting
                had_tool_calls = coder.num_tool_calls > 0
                coder.num_tool_calls = 0
                
                # Report implicit failure if tool calls existed but couldn't be processed
                if had_tool_calls and tool_call_response:
                    self.io.tool_warning("Tool calls were present but could not be processed")

                # Check if LLM wants to continue but didn't send tool calls
                content_lower = (coder.partial_response_content or "").lower()
                wants_to_continue = any(phrase in content_lower for phrase in [
                    # File reading intent
                    "let me read", "let me check", "i'll read", "i will read",
                    "need to read", "should read", "continue reading",
                    "few more", "more files", "next file", "also read",
                    # Investigation/exploration intent (common dead-end phrases)
                    "let me investigate", "i need to investigate",
                    "let me look", "i need to look", "let me explore",
                    "i'll investigate", "i will investigate",
                    "let me analyze", "i need to analyze", "i'll analyze",
                    "let me examine", "let me review", "let me search",
                    "need to check", "need to explore", "need to examine",
                    # Generic continuation markers
                    "i should", "i will", "i'll ", "i need to",
                    # Incomplete thinking markers (ends with these)
                ]) or content_lower.rstrip().endswith((
                    "let me", "i need to", "i will", "i'll",
                    "investigate", "explore", "analyze", "examine"
                ))

                if wants_to_continue and had_tool_calls:
                    coder.cur_messages.append({
                        "role": "user",
                        "content": Prompts.get().messages.go_ahead_read
                    })
                    continue

            # No tool calls to process, exit the loop
            break
