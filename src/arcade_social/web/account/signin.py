# @author Daniel McCoy Stephenson
"""The sign-in, registration and sign-out pages."""

from arcade_social import pages
from arcade_social.core.refused import Refused
from arcade_social.web.cookies import setAuthCookies
from arcade_social.web.csrf import csrfToken, readForm
from arcade_social.web.errors import STATUS, retryHeaders
from arcade_social.web.returns import returnUrlOf, withReturn
from arcade_social.web.session import signOut


def pageSignIn(request, error=None, notice=None, username="", status=200):
    returnUrl = returnUrlOf(request)
    request.html(
        status,
        pages.signIn(
            csrfToken(request), returnUrl, withReturn("/register", returnUrl), error, notice, username
        ),
    )


def afterSignIn(request, tokens, returnUrl):
    setAuthCookies(request, tokens)
    player = request.social.store.ensurePlayer(tokens.username)
    if player["display_name"] is None:
        request.redirect(withReturn("/welcome", returnUrl))
    else:
        request.redirect(returnUrl)


def postSignIn(request):
    fields = readForm(request)
    returnUrl = returnUrlOf(request, fields)
    username = fields.get("username", "").strip()
    csrf = csrfToken(request)
    try:
        tokens = request.social.accounts.signIn(username, fields.get("password", ""), request.clientIp())
    except Refused as e:
        registerUrl = withReturn("/register", returnUrl)
        page = pages.signIn(csrf, returnUrl, registerUrl, e.message, None, username[:50])
        request.html(STATUS[e.reason], page, retryHeaders(e))
        return
    afterSignIn(request, tokens, returnUrl)


def pageRegister(request, error=None, username="", status=200):
    returnUrl = returnUrlOf(request)
    request.html(
        status,
        pages.register(csrfToken(request), returnUrl, withReturn("/signin", returnUrl), error, username),
    )


def postRegister(request):
    fields = readForm(request)
    returnUrl = returnUrlOf(request, fields)
    username = fields.get("username", "").strip()
    csrf = csrfToken(request)
    signInUrl = withReturn("/signin", returnUrl)
    try:
        tokens = request.social.accounts.register(
            username, fields.get("password", ""), fields.get("password2", ""), request.clientIp()
        )
    except Refused as e:
        page = pages.register(csrf, returnUrl, signInUrl, e.message, username[:50])
        request.html(STATUS[e.reason], page, retryHeaders(e))
        return
    if tokens is None:
        request.redirect(signInUrl)
        return
    afterSignIn(request, tokens, returnUrl)


def postSignOut(request):
    fields = readForm(request)
    returnUrl = returnUrlOf(request, fields)
    signOut(request)
    request.redirect(returnUrl)
