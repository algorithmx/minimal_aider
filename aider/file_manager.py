"""
File set tracking, path resolution, content retrieval, and fence selection.

Extracted from Coder to isolate file management responsibilities.
"""

import base64
import mimetypes
import os
from pathlib import Path

from aider.exceptions import FileAccessError, FileOperationError
from aider.utils import is_image_file


def wrap_fence(name):
    return f"<{name}>", f"</{name}>"


all_fences = [
    ("`" * 3, "`" * 3),
    ("`" * 4, "`" * 4),
    wrap_fence("source"),
    wrap_fence("code"),
    wrap_fence("pre"),
    wrap_fence("codeblock"),
    wrap_fence("sourcecode"),
]


class FileManager:
    """Manages file sets, path resolution, and content retrieval."""

    def __init__(self, root, io, workspace_service=None):
        self.root = root
        self.io = io
        self.workspace_service = workspace_service
        self.abs_fnames = set()
        self.abs_read_only_fnames = set()
        self.allowed_fnames = set()
        self.fences = all_fences
        self.fence = self.fences[0]

    def initialize_files(self, fnames=None, allowed_fnames=None, read_only_fnames=None):
        """Process and register initial files (fnames + allowed_fnames) and read-only files."""
        from pathlib import Path

        from aider.prompts import Prompts
        from aider.utils import touch_file

        all_allowed = (fnames or []) + (allowed_fnames or [])
        for fname in all_allowed:
            try:
                abs_fname = self.abs_root_path(fname)
            except FileAccessError as e:
                self.io.tool_warning(str(e))
                continue

            fname_path = Path(abs_fname)
            if not fname_path.exists():
                if touch_file(fname_path):
                    self.io.file_created(fname_path)
                else:
                    p = Prompts.get()
                    self.io.tool_warning(p.errors.cannot_create.format(fname=fname_path))
                    continue

            if not fname_path.is_file():
                p = Prompts.get()
                self.io.tool_warning(p.errors.skipping_not_file.format(fname=fname_path))
                continue

            self.allowed_fnames.add(str(fname_path.resolve()))

        if self.allowed_fnames:
            self.io.files_allowed(len(self.allowed_fnames))

        if read_only_fnames:
            for fname in read_only_fnames:
                try:
                    abs_fname = self.abs_root_path(fname)
                except FileAccessError as e:
                    self.io.tool_warning(str(e))
                    continue
                if os.path.exists(abs_fname):
                    self.abs_read_only_fnames.add(abs_fname)
                else:
                    p = Prompts.get()
                    self.io.tool_warning(p.errors.read_only_not_exist.format(fname=fname))

    def abs_root_path(self, path):
        """Get absolute path. If path is already absolute, return it."""
        if self.workspace_service is not None:
            return str(self.workspace_service.resolve_path(path))

        p = Path(path)
        root_path = Path(self.root).resolve()
        if p.is_absolute():
            res = p.resolve()
        else:
            res = (root_path / path).resolve()

        # Containment check: ensure resolved path is within project root
        try:
            res.relative_to(root_path)
        except ValueError:
            raise FileAccessError(
                f"Path escapes project root: {path}",
                details=f"Resolved path: {res}"
            )

        return str(res)

    def get_rel_fname(self, fname):
        """Get relative filename from absolute path."""
        return os.path.relpath(fname, self.root)

    def get_abs_fnames_content(self):
        """Get content of tracked files."""
        for fname in list(self.abs_fnames):
            try:
                content = self.io.read_text(fname)
                yield fname, content
            except FileOperationError:
                # File can't be read - remove from tracking and notify
                relative_fname = self.get_rel_fname(fname)
                self.io.file_dropped(relative_fname)
                self.abs_fnames.remove(fname)

    def choose_fence(self):
        """Choose appropriate fence for code blocks."""
        all_content = ""
        for _fname, content in self.get_abs_fnames_content():
            all_content += content + "\n"
        for _fname in self.abs_read_only_fnames:
            try:
                content = self.io.read_text(_fname)
                all_content += content + "\n"
            except FileOperationError:
                # Skip files that can't be read
                pass

        lines = all_content.splitlines()
        chosen_fence = None
        for fence_open, fence_close in self.fences:
            if any(line.startswith(fence_open) or line.startswith(fence_close) for line in lines):
                continue
            chosen_fence = (fence_open, fence_close)
            break

        if chosen_fence:
            self.fence = chosen_fence
        else:
            self.fence = self.fences[0]
            self.io.tool_warning(
                f"Unable to find a fencing strategy! Falling back to: {self.fence[0]}...{self.fence[1]}"
            )

    def get_files_content(self, fnames=None):
        """Get formatted content of files."""
        if not fnames:
            fnames = self.abs_fnames

        prompt = ""
        for fname, content in self.get_abs_fnames_content():
            if not is_image_file(fname):
                relative_fname = self.get_rel_fname(fname)
                prompt += f"\n{relative_fname}\n{self.fence[0]}\n{content}{self.fence[1]}\n"

        return prompt

    def get_read_only_files_content(self):
        """Get content of read-only files."""
        prompt = ""
        for fname in self.abs_read_only_fnames:
            try:
                content = self.io.read_text(fname)
            except FileOperationError:
                continue
            if content is not None and not is_image_file(fname):
                relative_fname = self.get_rel_fname(fname)
                prompt += f"\n{relative_fname}\n{self.fence[0]}\n{content}{self.fence[1]}\n"
        return prompt

    def get_images_message(self, fnames, main_model):
        """Create message with image files."""
        supports_images = main_model.info.get("supports_vision")
        supports_pdfs = main_model.info.get("supports_pdf_input")
        supports_pdfs = supports_pdfs or "claude-3-5-sonnet-20241022" in main_model.name

        if not (supports_images or supports_pdfs):
            return None

        image_messages = []
        for fname in fnames:
            if not is_image_file(fname):
                continue

            mime_type, _ = mimetypes.guess_type(fname)
            if not mime_type:
                continue

            with open(fname, "rb") as image_file:
                encoded_string = base64.b64encode(image_file.read()).decode("utf-8")
            image_url = f"data:{mime_type};base64,{encoded_string}"
            rel_fname = self.get_rel_fname(fname)

            if mime_type.startswith("image/") and supports_images:
                image_messages += [
                    {"type": "text", "text": f"Image file: {rel_fname}"},
                    {"type": "image_url", "image_url": {"url": image_url, "detail": "high"}},
                ]
            elif mime_type == "application/pdf" and supports_pdfs:
                image_messages += [
                    {"type": "text", "text": f"PDF file: {rel_fname}"},
                    {"type": "image_url", "image_url": image_url},
                ]

        if not image_messages:
            return None

        return {"role": "user", "content": image_messages}

    def get_inchat_relative_files(self):
        """Get relative paths of files in chat."""
        return [self.get_rel_fname(fname) for fname in self.abs_fnames]

    def get_all_abs_files(self):
        """Get all absolute file paths."""
        return set(self.abs_fnames)


    def get_all_relative_files(self):
        """Get all known files."""
        return self.get_inchat_relative_files()
