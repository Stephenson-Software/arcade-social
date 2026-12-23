# @author Daniel McCoy Stephenson
"""Who is signed in, and one player's own data."""

from arcade_social.config import log
from arcade_social.web.api.lookup import notVerified, slugFor, withTime
from arcade_social.web.errors import ApiError
from arcade_social.web.session import requirePlayer, requireSignedIn, signedIn, signOut


def apiSession(request, caller):
    username = signedIn(request)
    player = request.social.store.player(username) if username else None
    request.json(
        200,
        {
            "signedIn": username is not None,
            "displayName": player["display_name"] if player is not None else None,
            "needsDisplayName": username is not None and (player is None or player["display_name"] is None),
            "signInUrl": request.config.publicUrl + "/signin",
            "accountUrl": request.config.publicUrl + "/account",
        },
    )


def apiSignOut(request, caller):
    request.jsonBody(())
    signOut(request)
    request.json(200, {"signedIn": False})


def apiMe(request, caller, slug):
    slug = slugFor(caller, slug)
    username, player = requirePlayer(request, create=False)
    bests, unlocks = request.social.scores.mine(player, slug, request.social.boards.get(slug))
    request.json(
        200,
        notVerified(
            {
                "slug": slug,
                "displayName": player["display_name"] if player else None,
                "bests": [withTime(best, "achievedAt") for best in bests],
                "achievements": [withTime(unlock, "unlockedAt") for unlock in unlocks],
            }
        ),
    )


def apiDeleteGame(request, caller, slug):
    slug = slugFor(caller, slug)
    request.jsonBody(())
    username, player = requirePlayer(request, create=False)
    removed = request.social.store.deleteGameData(player["id"], slug) if player else 0
    request.json(200, {"slug": slug, "deleted": removed})


def apiDeleteAll(request, caller):
    body = request.jsonBody(("confirm",))
    if body.get("confirm") != "delete":
        raise ApiError(400, 'send {"confirm": "delete"} to delete all of your data')
    deleted = request.social.accounts.deletePlayer(requireSignedIn(request))
    log("a player deleted their data")
    request.json(200, {"deleted": deleted})
