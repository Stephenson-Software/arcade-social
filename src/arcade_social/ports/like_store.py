# @author Daniel McCoy Stephenson
"""The LikeStore port."""


class LikeStore(object):
    """Who likes which game."""

    def like(self, playerId, slug):
        """The game's new count."""
        raise NotImplementedError

    def unlike(self, playerId, slug):
        """The game's new count."""
        raise NotImplementedError

    def likeCounts(self):
        """{slug: count}"""
        raise NotImplementedError

    def likedBy(self, playerId):
        raise NotImplementedError
