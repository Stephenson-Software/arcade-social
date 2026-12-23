# @author Daniel McCoy Stephenson
"""The Accounts port."""


class Accounts(object):
    """Who is signed in? Answers Tokens, or raises one of core.identity's errors; Unavailable means nobody knows."""

    def validate(self, accessToken):
        """The username, or None for a token that no longer counts."""
        raise NotImplementedError

    def refresh(self, refreshToken, clientIp=None):
        """New tokens. A refresh token works once."""
        raise NotImplementedError

    def login(self, username, password, clientIp=None):
        """New tokens."""
        raise NotImplementedError

    def register(self, username, password, clientIp=None):
        """Make the account."""
        raise NotImplementedError

    def logout(self, accessToken):
        """End that session."""
        raise NotImplementedError
