# @author Daniel McCoy Stephenson
"""The cookies: read, set, and the two that hold the sign-in tokens."""

import re

from arcade_social.core.identity import Unavailable

ACCESS_COOKIE = "__Host-play_at"
REFRESH_COOKIE = "__Host-play_rt"
CSRF_COOKIE = "__Host-play_csrf"
COOKIE_VALUE = re.compile(r"^[A-Za-z0-9._~+/=-]{1,4096}$")


def readCookie(request, name):
    for part in (request.headers.get("Cookie") or "").split(";"):
        key, _, value = part.strip().partition("=")
        if key == name:
            value = value.strip()
            return value if COOKIE_VALUE.match(value) else None
    return None


def setCookie(request, name, value, maxAge, sameSite="Lax"):
    # Host-only (no Domain), so only this host is ever sent it; the
    # __Host- prefix makes browsers enforce exactly that, plus Secure
    # and Path=/.
    cookie = "%s=%s; Path=/; Secure; HttpOnly; SameSite=%s" % (name, value, sameSite)
    if maxAge is not None:
        cookie += "; Max-Age=%d" % maxAge
    request.outCookies = [existing for existing in request.outCookies if not existing.startswith(name + "=")]
    request.outCookies.append(cookie)


def setAuthCookies(request, tokens):
    if not COOKIE_VALUE.match(tokens.access) or not COOKIE_VALUE.match(tokens.refresh):
        raise Unavailable("UserAuth returned a token that cannot be a cookie value")
    accessAge = max(1, int(tokens.expiresAt - request.social.clock()))
    setCookie(request, ACCESS_COOKIE, tokens.access, accessAge)
    setCookie(request, REFRESH_COOKIE, tokens.refresh, request.config.refreshDays * 86400)


def clearAuthCookies(request):
    setCookie(request, ACCESS_COOKIE, "", 0)
    setCookie(request, REFRESH_COOKIE, "", 0)
