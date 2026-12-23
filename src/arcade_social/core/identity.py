# @author Daniel McCoy Stephenson
"""What the account service answers: tokens, or why not."""


class UserAuthError(Exception):
    def __init__(self, message, status=None, retryAfter=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.retryAfter = retryAfter


class Rejected(UserAuthError):
    """401: wrong credentials, or a token that is expired, bad or revoked."""


class Invalid(UserAuthError):
    """400: UserAuth refused the input; the message is its own (safe to show)."""


class Conflict(UserAuthError):
    """409: the username (or email) is taken."""


class Busy(UserAuthError):
    """429: UserAuth's own rate limit, which sees this whole service as one client."""


class Unavailable(UserAuthError):
    """UserAuth could not be reached or failed (5xx, timeout, garbage)."""


class Tokens(object):
    __slots__ = ("access", "refresh", "username", "expiresAt")

    def __init__(self, access, refresh, username, expiresAt):
        self.access = access
        self.refresh = refresh
        self.username = username
        self.expiresAt = expiresAt
