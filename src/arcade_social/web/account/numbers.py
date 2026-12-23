# @author Daniel McCoy Stephenson
"""How the games are played, for an operator."""

import datetime

from arcade_social import activity, numbers, pages
from arcade_social.config import log
from arcade_social.web.account.missing import pageMissing
from arcade_social.web.returns import withReturn
from arcade_social.web.session import signedIn


def pageNumbers(request):
    """Anyone else signed in is told what an unknown address is told."""
    url = request.config.numbersUrl
    username = signedIn(request) if url else None
    if url and username is None:
        request.redirect(withReturn("/signin", request.config.publicUrl + "/numbers"))
        return
    if not request.social.accounts.isOperator(username):
        pageMissing(request)
        return
    half = activity.document(request.social.store, datetime.datetime.now(datetime.timezone.utc), numbers.DAYS)
    try:
        page = numbers.fetch(url, half)
    except numbers.NumbersUnavailable as e:
        log("the numbers page is unavailable: %s" % e)
        request.html(502, pages.message("No numbers", "The arcade gave no answer. Try again in a minute."))
        return
    request.html(200, page)
