# @author Daniel McCoy Stephenson
"""Choosing and changing the display name."""

from arcade_social import pages, ratelimit
from arcade_social.core.refused import Refused
from arcade_social.web.csrf import csrfToken, readForm
from arcade_social.web.returns import returnUrlOf, withReturn
from arcade_social.web.session import pageSession


def pageWelcome(request):
    session = pageSession(request)
    if session is None:
        return
    username, player = session
    returnUrl = returnUrlOf(request)
    if player["display_name"] is not None:
        request.redirect(returnUrl)
        return
    request.html(200, pages.chooseName(csrfToken(request), returnUrl))


def postWelcome(request):
    fields = readForm(request)
    session = pageSession(request)
    if session is None:
        return
    username, player = session
    returnUrl = returnUrlOf(request, fields)
    if player["display_name"] is not None:
        request.redirect(returnUrl)
        return
    name = fields.get("name", "")
    try:
        request.social.accounts.rename(username, name)
    except Refused as e:
        request.html(400, pages.chooseName(csrfToken(request), returnUrl, e.message, name))
        return
    request.redirect(returnUrl)


def pageChangeName(request):
    session = pageSession(request)
    if session is None:
        return
    username, player = session
    if player["display_name"] is None:
        request.redirect(withReturn("/welcome", request.config.publicUrl + "/account"))
        return
    request.html(
        200,
        pages.chooseName(
            csrfToken(request),
            request.config.publicUrl + "/account",
            None,
            "",
            player["display_name"],
            request.social.accounts.nextRename(player),
        ),
    )


def postChangeName(request):
    fields = readForm(request)
    session = pageSession(request)
    if session is None:
        return
    username, player = session
    request.limit(ratelimit.ACCOUNT_FORMS_PER_PLAYER, player["id"])
    name = fields.get("name", "")
    try:
        request.social.accounts.rename(username, name)
    except Refused as e:
        request.html(
            400,
            pages.chooseName(
                csrfToken(request),
                request.config.publicUrl + "/account",
                e.message,
                name,
                player["display_name"],
                request.social.accounts.nextRename(player),
            ),
        )
        return
    request.redirect("/account")
