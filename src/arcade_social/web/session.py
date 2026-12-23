# @author Daniel McCoy Stephenson
"""Who is asking, worked out from the sign-in cookies, and signing out."""

from arcade_social.core.identity import Busy, Invalid, Rejected, Unavailable
from arcade_social.web.cookies import (
    ACCESS_COOKIE,
    REFRESH_COOKIE,
    clearAuthCookies,
    readCookie,
    setAuthCookies,
)
from arcade_social.web.errors import ApiError
from arcade_social.web.returns import withReturn


def signedIn(request):
    """The signed-in UserAuth username, or None. Refreshes an expired
    access token with the refresh cookie (setting new cookies on this
    response) and clears cookies UserAuth no longer accepts."""
    if request.sessionKnown:
        return request.session
    username = None
    access = readCookie(request, ACCESS_COOKIE)
    refresh = readCookie(request, REFRESH_COOKIE)
    if access:
        username = request.social.userauth.validate(access)
    if username is None and refresh:
        try:
            tokens = request.social.userauth.refresh(refresh, clientIp=request.clientIp())
            setAuthCookies(request, tokens)
            username = tokens.username
        except (Rejected, Invalid):
            clearAuthCookies(request)
        except Busy:
            # UserAuth's shared limit: signed out for this request only.
            pass
    elif username is None and access:
        clearAuthCookies(request)
    request.session = username
    request.sessionKnown = True
    return username


def requireSignedIn(request):
    username = signedIn(request)
    if username is None:
        raise ApiError(401, "sign in required", signIn=request.config.publicUrl + "/signin")
    return username


def requirePlayer(request, create=True):
    """(username, player row) for a signed-in caller, or a 401. With
    create=False (reads) the row may be None: a read never writes."""
    username = requireSignedIn(request)
    if not create:
        return username, request.social.store.player(username)
    return username, request.social.store.ensurePlayer(username)


def signOut(request):
    access = readCookie(request, ACCESS_COOKIE)
    refresh = readCookie(request, REFRESH_COOKIE)
    if not access and refresh:
        # Revoke the session even when the access token has lapsed.
        try:
            access = request.social.userauth.refresh(refresh, clientIp=request.clientIp()).access
        except (Rejected, Invalid, Busy, Unavailable):
            access = None
    if access:
        request.social.userauth.logout(access)
    clearAuthCookies(request)
    request.session = None
    request.sessionKnown = True


def pageSession(request):
    """(username, player) for a page that needs a signed-in player, or
    None after redirecting to the sign-in page."""
    username = signedIn(request)
    if username is None:
        request.drain()
        request.redirect(withReturn("/signin", request.config.publicUrl + request.path.split("?")[0]), 303)
        return None
    return username, request.social.store.ensurePlayer(username)
