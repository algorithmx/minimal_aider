class Analytics:
    def __init__(self, logfile=None, permanently_disable=False, posthog_host=None,
                 posthog_project_api_key=None):
        self.logfile = logfile
        self.permanently_disable = permanently_disable

    def event(self, event_name, **kwargs):
        pass

    def enable(self):
        pass

    def disable(self, permanently=False):
        pass

    def need_to_ask(self, analytics_arg):
        return False

    def save_data(self):
        pass
