# @author Daniel McCoy Stephenson
"""Why a rule said no, in the rules' own words: HTTP statuses belong to the web layer."""

INVALID = "invalid"
WRONG_LOGIN = "wrong-login"
FORBIDDEN = "forbidden"
MISSING = "missing"
TAKEN = "taken"
NEEDS_NAME = "needs-name"
OUTSIDE_LIMITS = "outside-limits"
TOO_OFTEN = "too-often"
UNAVAILABLE = "unavailable"


class Refused(Exception):
    """`message` is safe to show; `retryAfter` is in seconds; `extra` goes into the JSON answer."""

    def __init__(self, reason, message, retryAfter=None, **extra):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.retryAfter = retryAfter
        self.extra = extra


def checkLimit(limits, limit, key):
    wait = limits.hit(limit, key)
    if wait:
        raise Refused(TOO_OFTEN, "too many requests; try again later", retryAfter=wait)
