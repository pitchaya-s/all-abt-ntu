"""A stand-in for the shared Microsoft session, for services that sign in through it."""


class FakeMicrosoftSession:
    """Hands out fixed site cookies and records each sign-in it was asked for."""

    def __init__(self, cookies=(), *, problem=None, error=None):
        self.cookies = list(cookies)
        self.problem = problem
        self.error = error
        self.calls = []

    def sign_in_problem(self, revision):
        return self.problem

    async def site_session(self, entry_url, **options):
        self.calls.append((entry_url, options["expected_revision"]))
        if self.error is not None:
            raise self.error
        return list(self.cookies)
