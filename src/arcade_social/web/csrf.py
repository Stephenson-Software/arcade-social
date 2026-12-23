# @author Daniel McCoy Stephenson
"""The forms' own token (double-submit cookie) and the checks before a form is read."""

import hmac
import secrets

from urllib.parse import parse_qs

from arcade_social.web.cookies import CSRF_COOKIE, readCookie, setCookie
from arcade_social.web.errors import PageError
from arcade_social.web.exchange import MAX_FORM_BYTES


def csrfToken(request):
    """The form CSRF token: the existing cookie, or a new one set now."""
    if request.csrfToken is None:
        token = readCookie(request, CSRF_COOKIE)
        if not token or len(token) < 32:
            token = secrets.token_urlsafe(32)
            setCookie(request, CSRF_COOKIE, token, None, sameSite="Strict")
        request.csrfToken = token
    return request.csrfToken


def readForm(request):
    """A POSTed form, after the CSRF checks: the Origin must be this
    service's own and the form's token must match the cookie."""
    if request.headers.get("Origin") != request.config.serviceOrigin:
        request.drain()
        raise PageError(403, "This form must be sent from %s." % request.config.serviceOrigin)
    contentType = (request.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if contentType != "application/x-www-form-urlencoded":
        request.drain()
        raise PageError(415, "Unsupported form encoding.")
    try:
        raw = request.readBody(MAX_FORM_BYTES).decode("utf-8")
    except UnicodeError:
        raise PageError(400, "The form could not be read.")
    fields = dict((key, values[0]) for key, values in parse_qs(raw, keep_blank_values=True).items())
    cookie = readCookie(request, CSRF_COOKIE)
    token = fields.get("csrf", "")
    if not cookie or not token or not hmac.compare_digest(cookie.encode("utf-8"), token.encode("utf-8")):
        raise PageError(403, "This form has expired. Go back, reload the page and try again.")
    return fields
