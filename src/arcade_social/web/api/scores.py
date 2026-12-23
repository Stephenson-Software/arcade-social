# @author Daniel McCoy Stephenson
"""Leaderboards (RFC 0014)."""

from arcade_social.core.scores import scoreValue
from arcade_social.web.api.lookup import (
    boardOf,
    gameCaller,
    listedDeclarations,
    notVerified,
    slugFor,
    withTime,
)
from arcade_social.web.errors import ApiError
from arcade_social.web.patterns import RUN
from arcade_social.web.session import requirePlayer


def apiScore(request, caller, board):
    slug = gameCaller(caller, "scores")
    declared = boardOf(request, slug, board)
    body = request.jsonBody(("value", "run"))
    if "value" not in body:
        raise ApiError(400, "value is required")
    value = scoreValue(declared, body["value"])
    run = body.get("run")
    if run is not None and (not isinstance(run, str) or not RUN.match(run)):
        raise ApiError(400, "run must be 1-64 characters of letters, digits and . _ : -")
    username, player = requirePlayer(request)
    result = request.social.scores.submit(player, slug, declared, value, run)
    request.json(
        200,
        notVerified(
            {
                "slug": slug,
                "board": declared.id,
                "best": result["best"],
                "improved": result["improved"],
                "rank": result["rank"],
            }
        ),
    )


def apiBoards(request, caller, slug):
    declarations = listedDeclarations(request, slug)
    boards = [board.describe() for board in declarations.listBoards()] if declarations else []
    request.json(200, notVerified({"slug": slug, "boards": boards}), cache="public, max-age=60")


def apiTop(request, caller, slug, board):
    declared = boardOf(request, slug, board)
    limit = request.intParam("limit", 10, 1, 100)
    entries, total = request.social.scores.top(slug, declared, limit)
    entries = [withTime(entry, "achievedAt") for entry in entries]
    request.json(
        200,
        notVerified({"slug": slug, "board": declared.describe(), "entries": entries, "total": total}),
        cache="public, max-age=15",
    )


def apiChampions(request, caller):
    """Every declared board of every game arcade serves, with its #1
    entry or null: what the hall's Hall of Fame shows, in one request
    and one query instead of one per game and one per board."""
    listed = [
        {
            "slug": slug,
            "board": board.describe(),
            "top": withTime(entry, "achievedAt") if entry is not None else None,
        }
        for slug, board, entry in request.social.scores.champions(
            request.social.registry, request.social.boards
        )
    ]
    request.json(200, notVerified({"boards": listed}), cache="public, max-age=60")


def apiAround(request, caller, slug, board):
    slug = slugFor(caller, slug)
    declared = boardOf(request, slug, board)
    window = request.intParam("window", 5, 1, 25)
    username, player = requirePlayer(request, create=False)
    entries, mine = request.social.scores.around(player, slug, declared, window)
    entries = [withTime(entry, "achievedAt") for entry in entries]
    request.json(
        200, notVerified({"slug": slug, "board": declared.describe(), "entries": entries, "me": mine})
    )
