class ChatSummary:
    def __init__(self, models=None, max_tokens=None):
        self.models = models or []
        self.max_tokens = max_tokens

    def summarize_all(self, messages):
        return messages
