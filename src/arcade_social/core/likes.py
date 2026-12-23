# @author Daniel McCoy Stephenson
"""Likes (RFC 0015)."""

from arcade_social.core import limits as L
from arcade_social.core.refused import checkLimit


class LikeRules(object):
    def __init__(self, store, limits):
        self.store = store
        self.limits = limits

    def like(self, player, slug):
        checkLimit(self.limits, L.API_WRITES_PER_PLAYER, player["id"])
        return self.store.like(player["id"], slug)

    def unlike(self, player, slug):
        if player is None:
            return self.store.likeCounts().get(slug, 0)
        checkLimit(self.limits, L.API_WRITES_PER_PLAYER, player["id"])
        return self.store.unlike(player["id"], slug)

    def counts(self, registry):
        """Likes per game; a game that has left the registry is not listed."""
        return dict(
            (slug, n) for slug, n in self.store.likeCounts().items() if registry.get(slug) is not None
        )

    def mine(self, player):
        return self.store.likedBy(player["id"]) if player is not None else []
