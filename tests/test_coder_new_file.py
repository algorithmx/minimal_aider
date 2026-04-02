"""
Tests for new file creation capability in Coder.
"""

import pytest
from pathlib import Path


class TestNewFileCreation:
    """Tests for creating new files via SEARCH/REPLACE blocks."""

    def test_new_file_creation_allowed(self, tmp_path, monkeypatch):
        """Test that new files can be created with empty SEARCH section."""
        from aider.coder import Coder
        from aider.io import InputOutput
        from aider.llm_client import Model
        
        # Create a mock model that doesn't need real API
        mock_model = type('MockModel', (), {
            'name': 'test-model',
            'streaming': False,
            'info': {'max_input_tokens': 100000},
            'use_system_prompt': True,
            'system_prompt_prefix': None,
            'token_count': lambda self, x: 100,
        })()
        
        # Create IO
        io = InputOutput()
        
        # Create coder with no initial files
        coder = Coder(main_model=mock_model, io=io, fnames=[])
        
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
        
        # Temporarily change root to tmp_path so file is created there
        original_root = coder.root
        coder.root = str(tmp_path)
        
        try:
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
            
        finally:
            coder.root = original_root

    def test_existing_file_edit_requires_chat(self, tmp_path, monkeypatch):
        """Test that editing existing files still requires them to be in chat."""
        from aider.coder import Coder
        from aider.io import InputOutput
        
        # Create an existing file not in chat
        existing_file = tmp_path / "existing.py"
        existing_file.write_text("def old():\n    pass\n")
        
        mock_model = type('MockModel', (), {
            'name': 'test-model',
            'streaming': False,
            'info': {'max_input_tokens': 100000},
            'use_system_prompt': True,
            'system_prompt_prefix': None,
            'token_count': lambda self, x: 100,
        })()
        
        io = InputOutput()
        
        # Create coder without the existing file
        coder = Coder(main_model=mock_model, io=io, fnames=[])
        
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
        
        original_root = coder.root
        coder.root = str(tmp_path)
        
        try:
            edited = coder.apply_updates()
            
            # Should NOT have edited the file (not in chat)
            assert len(edited) == 0
            
            # File should be unchanged
            content = existing_file.read_text()
            assert "def old():" in content
            
        finally:
            coder.root = original_root

    def test_new_file_with_subdirectory(self, tmp_path, monkeypatch):
        """Test creating new files in subdirectories."""
        from aider.coder import Coder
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
        coder = Coder(main_model=mock_model, io=io, fnames=[])
        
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
        
        original_root = coder.root
        coder.root = str(tmp_path)
        
        try:
            edited = coder.apply_updates()
            
            # Should have created the file
            assert len(edited) == 1
            
            # File should exist in subdirectory
            new_file = tmp_path / "src" / "utils" / "helper.py"
            assert new_file.exists()
            
        finally:
            coder.root = original_root
