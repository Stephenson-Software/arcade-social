# @author Daniel McCoy Stephenson
"""Finding the game, board or achievement a request names."""

from arcade_social import origins
from arcade_social.core.dates import iso
from arcade_social.web.errors import ApiError
from arcade_social.web.patterns import ID, LAYOUT, SLUG

NOT_VERIFIED = "Scores are reported by players' browsers and are not verified."


def gameCaller(caller, what):
    if caller.kind != origins.GAME:
        raise ApiError(403, "%s come only from the game's own page" % what)
    return caller.slug


def slugFor(caller, slug):
    """A slug named in the path: a game's page may name only its own."""
    if not SLUG.match(slug):
        raise ApiError(404, "no such game")
    if caller.kind == origins.GAME and caller.slug != slug:
        raise ApiError(403, "a game's page may act only for its own game")
    return slug


def declarationsOf(request, slug):
    if not SLUG.match(slug):
        raise ApiError(404, "no such game")
    declarations = request.social.boards.get(slug)
    if declarations is None:
        raise ApiError(404, "%s declares no boards or achievements" % slug)
    return declarations


def listedDeclarations(request, slug):
    """For the public listings: a game in arcade's registry that
    declares nothing has empty lists (200), so a page can ask "does
    this game have boards?" without a 404 for the common answer "no".
    A slug arcade does not serve is still a 404."""
    if not SLUG.match(slug):
        raise ApiError(404, "no such game")
    declarations = request.social.boards.get(slug)
    if declarations is None and request.social.registry.get(slug) is None:
        raise ApiError(404, "no such game")
    return declarations


def boardOf(request, slug, boardId):
    board = declarationsOf(request, slug).board(boardId) if ID.match(boardId) else None
    if board is None:
        raise ApiError(404, "no such board")
    return board


def notVerified(payload):
    payload["verified"] = False
    payload["notice"] = NOT_VERIFIED
    return payload


def layoutKey(value):
    if not isinstance(value, str) or not LAYOUT.match(value):
        raise ApiError(400, "layout must be 1-64 characters of letters, digits and . _ : -")
    return value


def withTime(entry, field):
    """entry, with that stored time as text."""
    entry[field] = iso(entry[field])
    return entry
