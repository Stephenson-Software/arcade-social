# @author Daniel McCoy Stephenson
"""The account page: hall presence and deleting everything."""

from arcade_social import pages, ratelimit
from arcade_social.config import log
from arcade_social.core.refused import FORBIDDEN, Refused
from arcade_social.web.csrf import csrfToken, readForm
from arcade_social.web.returns import returnUrlOf, withReturn
from arcade_social.web.session import pageSession, signOut


def pageRoot(request):
    request.redirect("/account", 302)


def pageAccount(request, error=None, notice=None, status=200):
    session = pageSession(request)
    if session is None:
        return
    username, player = session
    if player["display_name"] is None and error is None and notice is None:
        request.redirect(withReturn("/welcome", request.config.publicUrl + "/account"))
        return
    request.html(
        status,
        pages.account(
            csrfToken(request),
            username,
            player["display_name"],
            request.social.store.summary(username),
            returnUrlOf(request),
            error,
            notice,
            request.social.accounts.nextRename(player),
            bool(player["hall_presence"]),
            request.config.hallPresence == "off",
        ),
    )


def postPresence(request):
    fields = readForm(request)
    session = pageSession(request)
    if session is None:
        return
    username, player = session
    request.limit(ratelimit.ACCOUNT_FORMS_PER_PLAYER, player["id"])
    if fields.get("show") == "on" and request.social.hall.switchedOff():
        pageAccount(request, error="Presence in the arcade hall is switched off for now.", status=503)
        return
    if fields.get("show") == "on":
        try:
            request.social.hall.optIn(username, player)
        except Refused as e:
            excluded = e.reason == FORBIDDEN
            error = "This account cannot appear in the hall." if excluded else "Choose a display name first."
            pageAccount(request, error=error, status=403 if excluded else 400)
            return
        notice = "You now appear in the arcade hall, by display name, while you have it open."
    else:
        request.social.hall.optOut(player)
        notice = "You no longer appear in the arcade hall."
    pageAccount(request, notice=notice)


def postDelete(request):
    fields = readForm(request)
    session = pageSession(request)
    if session is None:
        return
    username, player = session
    if fields.get("confirm", "").strip().lower() != "delete":
        pageAccount(request, error="Type delete to confirm.", status=400)
        return
    request.social.accounts.deletePlayer(username)
    log("a player deleted their data")
    signOut(request)
    request.html(
        200,
        pages.message(
            "Your data is deleted",
            "Every score, achievement, like, cloud save, your hall presence and your display name "
            "are gone from this service, "
            "and you are signed out. Your UserAuth account itself still exists.",
            request.config.defaultReturn,
            "Back to the games",
        ),
    )
