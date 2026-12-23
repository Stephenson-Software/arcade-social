# @author Daniel McCoy Stephenson
"""The HTML pages on the service's own origin."""

from arcade_social import pages
from arcade_social.web.account import export, name, numbers, overview, saves, signin
from arcade_social.web.account.missing import pageMissing
from arcade_social.web.errors import ApiError, PageError

PAGES = {
    ("GET", "/"): overview.pageRoot,
    ("GET", "/signin"): signin.pageSignIn,
    ("POST", "/signin"): signin.postSignIn,
    ("GET", "/register"): signin.pageRegister,
    ("POST", "/register"): signin.postRegister,
    ("GET", "/welcome"): name.pageWelcome,
    ("POST", "/welcome"): name.postWelcome,
    ("GET", "/account"): overview.pageAccount,
    ("GET", "/account/name"): name.pageChangeName,
    ("POST", "/account/name"): name.postChangeName,
    ("GET", "/account/export"): export.pageExport,
    ("GET", "/account/saves"): saves.pageSaves,
    ("GET", "/account/saves/download"): saves.pageSavesDownload,
    ("POST", "/account/saves/delete"): saves.postSavesDelete,
    ("POST", "/account/delete"): overview.postDelete,
    ("POST", "/account/presence"): overview.postPresence,
    ("POST", "/signout"): signin.postSignOut,
    ("GET", "/numbers"): numbers.pageNumbers,
}


def answer(request, path):
    page = PAGES.get(("GET" if request.command == "HEAD" else request.command, path))
    if page is None:
        pageMissing(request)
        return
    try:
        page(request)
    except PageError as e:
        request.html(e.status, pages.message("Something went wrong", e.message, "/account", "Your account"))
    except ApiError as e:
        if e.status == 429:
            request.html(
                e.status, pages.message("Please wait", "Too many attempts. Try again later."), e.headers
            )
        else:
            request.html(e.status, pages.message("Something went wrong", e.message), e.headers)
