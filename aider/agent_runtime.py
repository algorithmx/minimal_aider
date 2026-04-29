"""Runtime owner for conversation-state transitions and orchestration helpers."""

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


class AgentRuntime:
    """Owns mutable conversation state and runtime-oriented helper operations."""

    def __init__(self, state, main_model, message_builder, tool_runtime, io,
                 stream_handler, stream=False, add_cache_headers=False, verbose=False):
        self.state = state
        self.main_model = main_model
        self.message_builder = message_builder
        self.tool_runtime = tool_runtime
        self.io = io
        self.stream_handler = stream_handler
        self.stream = stream
        self.add_cache_headers = add_cache_headers
        self.verbose = verbose

    @property
    def cur_messages(self):
        return self.state.cur_messages

    @property
    def done_messages(self):
        return self.state.done_messages

    @property
    def partial_response_content(self):
        return self.state.partial_response_content

    @partial_response_content.setter
    def partial_response_content(self, value):
        self.state.partial_response_content = value

    @property
    def partial_response_tool_call(self):
        return self.state.partial_response_tool_call

    @partial_response_tool_call.setter
    def partial_response_tool_call(self, value):
        self.state.partial_response_tool_call = value

    @property
    def multi_response_content(self):
        return self.state.multi_response_content

    @multi_response_content.setter
    def multi_response_content(self, value):
        self.state.multi_response_content = value

    @property
    def aider_edited_files(self):
        return self.state.aider_edited_files

    def append_user_message(self, content: str):
        self.state.cur_messages += [{"role": "user", "content": content}]

    def append_assistant_reply(self):
        content = self.state.partial_response_content
        if content is None:
            content = ""
        self.state.cur_messages += [{"role": "assistant", "content": content}]

    def append_interrupt_messages(self, keyboard_interrupt_message: str, interrupted_reply: str):
        if self.state.cur_messages and self.state.cur_messages[-1]["role"] == "user":
            self.state.cur_messages[-1]["content"] += "\n" + keyboard_interrupt_message
        else:
            self.state.cur_messages += [{"role": "user", "content": keyboard_interrupt_message}]
        self.state.cur_messages += [{"role": "assistant", "content": interrupted_reply}]

    def append_followup_user_message(self, content: str):
        self.state.cur_messages.append({"role": "user", "content": content})

    def reset_response_state(self):
        self.state.partial_response_content = ""
        self.state.partial_response_tool_call = []
        self.state.multi_response_content = ""

    def reset_multi_response_content(self):
        self.state.multi_response_content = ""

    def append_response_chunk(self, content: str):
        self.state.multi_response_content += content
        self.state.partial_response_content = self.state.multi_response_content

    def set_partial_response_content(self, content: str):
        self.state.partial_response_content = content

    def append_partial_tool_call(self, chunk):
        self.state.partial_response_tool_call.append(chunk)

    def set_partial_tool_calls(self, chunks):
        self.state.partial_response_tool_call = chunks

    def sync_multi_response_to_partial(self, final=False):
        self.state.partial_response_content = self.state.multi_response_content
        return self.state.partial_response_content

    def finalize_response_cycle(self):
        self.sync_multi_response_to_partial(final=True)
        self.state.multi_response_content = ""

    def get_multi_response_content_in_progress(self, final=False):
        return self.state.multi_response_content

    def format_messages(self):
        return self.message_builder.format_messages(
            self.main_model,
            self.state.done_messages,
            self.state.cur_messages,
            add_cache_headers=self.add_cache_headers,
        )

    def process_tool_calls(self, tool_call_response):
        return self.tool_runtime.process_tool_calls(
            tool_call_response,
            self.state.cur_messages,
            self.state.aider_edited_files,
        )

    def get_tool_list(self):
        return self.tool_runtime.get_tool_list()

    def check_tokens(self, messages):
        """Check if messages fit within token limits."""
        input_tokens = self.main_model.token_count(messages)
        max_input_tokens = self.main_model.info.get("max_input_tokens") or 0

        if max_input_tokens and input_tokens >= max_input_tokens:
            p = Prompts.get()
            self.io.tool_error(
                p.ui.token_limit_exceeded.format(
                    input_tokens=input_tokens,
                    max_input_tokens=max_input_tokens,
                    model_name=self.main_model.name
                )
            )
            self.io.tool_output(p.ui.to_reduce_chat)
            self.io.tool_output(p.ui.reduce_drop)
            self.io.tool_output(p.ui.reduce_clear)
            self.io.tool_output(p.ui.reduce_smaller)

            if not self.io.confirm_ask(Prompts.get().messages.try_proceed):
                return False
        return True

    def _show_exhausted_error(self):
        """Show error when token limit is exhausted."""
        output_tokens = 0
        if self.partial_response_content:
            output_tokens = self.main_model.token_count(self.partial_response_content)
        max_output_tokens = self.main_model.info.get("max_output_tokens") or 0

        input_tokens = self.main_model.token_count(self.format_messages().all_messages())
        max_input_tokens = self.main_model.info.get("max_input_tokens") or 0

        total_tokens = input_tokens + output_tokens

        p = Prompts.get()
        res = ["", p.errors.token_limit_title.format(model_name=self.main_model.name), ""]
        res.append(p.errors.input_tokens.format(input_tokens=input_tokens, max_input_tokens=max_input_tokens))
        res.append(p.errors.output_tokens.format(output_tokens=output_tokens, max_output_tokens=max_output_tokens))
        res.append(p.errors.total_tokens.format(total_tokens=total_tokens, max_input_tokens=max_input_tokens))
        res.append("")
        res.append(p.errors.reduce_tokens_title)
        res.append(p.errors.reduce_tokens_drop)
        res.append(p.errors.reduce_tokens_clear)
        res.append(p.errors.reduce_tokens_split)

        self.io.tool_error("\n".join(res))

    def run_turn(self, inp):
        self.append_user_message(inp)
        pending_tool_followup = False

        while True:
            chunks = self.format_messages()
            messages = chunks.all_messages()

            if not self.check_tokens(messages):
                return

            if self.verbose:
                from aider.utils import show_messages

                show_messages(messages)

            self.reset_multi_response_content()

            retry_delay = 0.125
            api_ex = AnthropicExceptions()
            exhausted = False
            interrupted = False

            try:
                while True:
                    try:
                        yield from self.stream_handler.send(self, messages)
                        break
                    except api_ex.exceptions_tuple() as err:
                        ex_info = api_ex.get_ex_info(err)

                        if ex_info.name == "ContextWindowExceededError":
                            exhausted = True
                            self.io.token_limit_hit(
                                "context_window",
                                self.main_model.token_count(messages)
                                if hasattr(self.main_model, "token_count")
                                else 0,
                            )
                            break

                        should_retry = ex_info.retry
                        if should_retry:
                            retry_delay *= 2
                            if retry_delay > RETRY_TIMEOUT:
                                should_retry = False

                        if not should_retry:
                            self.io.retry_exhausted(str(err))
                            if ex_info.description:
                                self.io.tool_error(ex_info.description)
                            break

                        self.io.api_error(str(err), will_retry=True, delay=retry_delay)
                        if ex_info.description:
                            self.io.tool_warning(ex_info.description)
                        time.sleep(retry_delay)
                        continue

                    except KeyboardInterrupt:
                        interrupted = True
                        break

                    except FinishReasonLength:
                        self.io.token_limit_hit("output_limit")
                        if not self.main_model.info.get("supports_assistant_prefill"):
                            exhausted = True
                            break

                        self.multi_response_content = self.get_multi_response_content_in_progress()

                        if messages[-1]["role"] == "assistant":
                            messages[-1]["content"] = self.multi_response_content
                        else:
                            messages.append(
                                dict(
                                    role="assistant",
                                    content=self.multi_response_content,
                                    prefix=True,
                                )
                            )

                    except Exception as err:
                        lines = traceback.format_exception(type(err), err, err.__traceback__)
                        self.io.tool_warning("".join(lines))
                        self.io.tool_error(str(err))
                        self.io.retry_exhausted(f"Unexpected error: {err}")
                        return
            finally:
                self.finalize_response_cycle()

            self.io.tool_output()
            self.append_assistant_reply()

            if exhausted:
                self._show_exhausted_error()
                return

            if interrupted:
                self.append_interrupt_messages(
                    Prompts.get().messages.keyboard_interrupt,
                    Prompts.get().messages.interrupted_reply,
                )
                return

            tool_call_response = build_tool_call_from_chunks(self.partial_response_tool_call)

            if self.tool_runtime.num_tool_calls >= self.tool_runtime.max_tool_calls:
                self.io.tool_warning(
                    Prompts.get().errors.max_tool_calls.format(max=self.tool_runtime.max_tool_calls)
                )
                self.tool_runtime.num_tool_calls = 0
                break

            tool_result = self.process_tool_calls(tool_call_response)
            if tool_result:
                pending_tool_followup = True
                continue

            had_tool_calls = pending_tool_followup
            pending_tool_followup = False
            self.tool_runtime.num_tool_calls = 0

            if had_tool_calls and tool_call_response:
                self.io.tool_warning("Tool calls were present but could not be processed")

            content_lower = (self.partial_response_content or "").lower()
            wants_to_continue = any(phrase in content_lower for phrase in [
                "let me read", "let me check", "i'll read", "i will read",
                "need to read", "should read", "continue reading",
                "few more", "more files", "next file", "also read",
                "let me investigate", "i need to investigate",
                "let me look", "i need to look", "let me explore",
                "i'll investigate", "i will investigate",
                "let me analyze", "i need to analyze", "i'll analyze",
                "let me examine", "let me review", "let me search",
                "need to check", "need to explore", "need to examine",
                "i should", "i will", "i'll ", "i need to",
            ]) or content_lower.rstrip().endswith((
                "let me", "i need to", "i will", "i'll",
                "investigate", "explore", "analyze", "examine"
            ))

            if wants_to_continue and had_tool_calls:
                self.append_followup_user_message(Prompts.get().messages.go_ahead_read)
                continue

            break
