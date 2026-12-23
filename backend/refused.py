"""A request that can't be done, in words for the person who asked. Code deep in
a feature raises it; app.py turns it into the answer ({error, code}) for the site
and the bot alike."""


class Refused(Exception):
    def __init__(self, message, status=400, code=None):
        super().__init__(message)
        self.message, self.status, self.code = message, status, code
