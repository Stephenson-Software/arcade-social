# @author Daniel McCoy Stephenson
"""Refusals on their way to becoming answers."""

from arcade_social.core import refused as why


class ApiError(Exception):
    def __init__(self, status, message, headers=(), **extra):
        super().__init__(message)
        self.status = status
        self.message = message
        self.headers = tuple(headers)
        self.extra = extra


class PageError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


STATUS = {
    why.INVALID: 400,
    why.WRONG_LOGIN: 401,
    why.FORBIDDEN: 403,
    why.MISSING: 404,
    why.TAKEN: 409,
    why.NEEDS_NAME: 409,
    why.OUTSIDE_LIMITS: 422,
    why.TOO_OFTEN: 429,
    why.UNAVAILABLE: 503,
}


def retryHeaders(refused):
    return () if refused.retryAfter is None else (("Retry-After", str(refused.retryAfter)),)


def asApiError(refused, publicUrl):
    extra = dict(refused.extra)
    if refused.reason == why.NEEDS_NAME:
        extra["welcome"] = publicUrl + "/welcome"
    return ApiError(STATUS[refused.reason], refused.message, headers=retryHeaders(refused), **extra)
