"""
Tests for new file creation capability in Coder.
"""

import pytest
from pathlib import Path


def _make_coder(tmp_path, fnames=None):
    """Helper to create a Coder instance with mocked dependencies."""
    from aider.di import create_coder
    from aider.io import InputOutput

    mock_model = type('MockModel', (), {
        'name': 'test-model',
        'streaming': False,
        'info': {'max_input_tokens': 100000},
        'use_system_prompt': True,
        'system_prompt_prefix': None,
        'token_count': lambda self, x: 100,
    })()

    io = InputOutput()
    return create_coder(
        main_model=mock_model,
        io=io,
        fnames=fnames or [],
        root=str(tmp_path),
    )


class TestNewFileCreation:
    """Tests for creating new files via SEARCH/REPLACE blocks."""

    def test_new_file_creation_allowed(self, tmp_path, monkeypatch):
        """Test that new files can be created with empty SEARCH section."""
        coder = _make_coder(tmp_path, fnames=[])
        
        # Simulate LLM response creating a new file
        coder.partial_response_content = """
new_file.py
```python
<<<<<<< SEARCH
=======
def hello():
    print("Hello, World!")
>>>>>>> REPLACE
```
"""
        coder.fence = ("```", "```")
        
        # Apply updates
        new_file_path = tmp_path / "new_file.py"
        edited = coder.apply_updates()
        
        # Should have created the file
        assert len(edited) == 1
        assert str(new_file_path) in edited or any('new_file.py' in p for p in edited)
        
        # File should exist and have correct content
        abs_path = coder.abs_root_path("new_file.py")
        assert Path(abs_path).exists()
        content = Path(abs_path).read_text()
        assert "def hello():" in content
        assert "Hello, World!" in content
        
        # File should be added to chat
        assert abs_path in coder.abs_fnames

    def test_existing_file_edit_requires_chat(self, tmp_path, monkeypatch):
        """Test that editing existing files still requires them to be in chat."""
        # Create an existing file not in chat
        existing_file = tmp_path / "existing.py"
        existing_file.write_text("def old():\n    pass\n")
        
        coder = _make_coder(tmp_path, fnames=[])
        
        # Try to edit the existing file (not in chat)
        coder.partial_response_content = f"""
{existing_file.name}
```python
<<<<<<< SEARCH
def old():
    pass
=======
def new():
    return 42
>>>>>>> REPLACE
```
"""
        coder.fence = ("```", "```")
        
        edited = coder.apply_updates()
        
        # Should NOT have edited the file (not in chat)
        assert len(edited) == 0
        
        # File should be unchanged
        content = existing_file.read_text()
        assert "def old():" in content

    def test_new_file_with_subdirectory(self, tmp_path, monkeypatch):
        """Test creating new files in subdirectories."""
        coder = _make_coder(tmp_path, fnames=[])
        
        # Try to create file in subdirectory
        coder.partial_response_content = """
src/utils/helper.py
```python
<<<<<<< SEARCH
=======
def helper():
    pass
>>>>>>> REPLACE
```
"""
        coder.fence = ("```", "```")
        
        edited = coder.apply_updates()
        
        # Should have created the file
        assert len(edited) == 1
        
        # File should exist in subdirectory
        new_file = tmp_path / "src" / "utils" / "helper.py"
        assert new_file.exists()
        
        # Content should be correct
        content = new_file.read_text()
        assert "def helper():" in content
        
        # File should be added to chat
        assert str(new_file) in coder.abs_fnames
