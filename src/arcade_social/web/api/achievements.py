# @author Daniel McCoy Stephenson
"""Achievements (RFC 0014)."""

from arcade_social.core.dates import iso
from arcade_social.web.api.lookup import declarationsOf, gameCaller, listedDeclarations, notVerified
from arcade_social.web.errors import ApiError
from arcade_social.web.patterns import ID
from arcade_social.web.session import requirePlayer


def apiUnlock(request, caller, achievement):
    slug = gameCaller(caller, "achievements")
    declared = declarationsOf(request, slug).achievement(achievement) if ID.match(achievement) else None
    if declared is None:
        raise ApiError(404, "no such achievement")
    request.jsonBody(())
    username, player = requirePlayer(request)
    newly, unlockedAt = request.social.scores.unlock(player, slug, declared)
    request.json(
        200,
        notVerified(
            {
                "slug": slug,
                "achievement": declared.id,
                "unlocked": True,
                "newlyUnlocked": newly,
                "unlockedAt": iso(unlockedAt),
            }
        ),
    )


def apiAchievements(request, caller, slug):
    players, listed = request.social.scores.achievements(slug, listedDeclarations(request, slug))
    request.json(
        200,
        notVerified({"slug": slug, "players": players, "achievements": listed}),
        cache="public, max-age=60",
    )
