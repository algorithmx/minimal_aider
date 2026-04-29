"""Heuristic token counting."""


class TokenCounter:
    """Count tokens using a simple character heuristic."""

    @staticmethod
    def count(messages):
        """Count tokens using local heuristic (~4 chars per token)."""
        if isinstance(messages, list):
            total = 0
            for m in messages:
                c = m.get("content", "")
                if c is None:
                    continue
                total += len(c) if isinstance(c, str) else len(str(c))
            return total // 4

        if isinstance(messages, str):
            return len(messages) // 4

        return 0

    @staticmethod
    def tokenizer(text):
        """No local tokenizer available."""
        return None
