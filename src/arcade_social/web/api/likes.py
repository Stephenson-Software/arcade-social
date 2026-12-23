# @author Daniel McCoy Stephenson
"""Likes (RFC 0015)."""

from arcade_social.web.api.lookup import slugFor
from arcade_social.web.errors import ApiError
from arcade_social.web.session import requirePlayer, requireSignedIn


def apiLike(request, caller, slug):
    slug = slugFor(caller, slug)
    if request.social.registry.get(slug) is None:
        raise ApiError(404, "no such game")
    request.jsonBody(())
    username, player = requirePlayer(request)
    request.json(200, {"slug": slug, "count": request.social.likes.like(player, slug), "liked": True})


def apiUnlike(request, caller, slug):
    # No registry check: a like on a game that has left the registry
    # can still be removed (RFC 0015 §1).
    slug = slugFor(caller, slug)
    request.jsonBody(())
    username, player = requirePlayer(request, create=False)
    request.json(200, {"slug": slug, "count": request.social.likes.unlike(player, slug), "liked": False})


def apiLikeCounts(request, caller):
    request.json(200, request.social.likes.counts(request.social.registry), cache="public, max-age=15")


def apiMyLikes(request, caller):
    player = request.social.store.player(requireSignedIn(request))
    request.json(200, request.social.likes.mine(player))
