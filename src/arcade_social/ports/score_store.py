# @author Daniel McCoy Stephenson
"""The ScoreStore port."""


class ScoreStore(object):
    """Scores and achievements, kept."""

    def submitScore(self, playerId, slug, board, value, run=None):
        """{best, improved, rank}, or None past the board's hourly cap."""
        raise NotImplementedError

    def logRefused(self, playerId, slug, board, value, run, reason):
        raise NotImplementedError

    def top(self, slug, board, limit):
        """(entries, total)"""
        raise NotImplementedError

    def champions(self):
        """{(slug, board): {order: entry}}"""
        raise NotImplementedError

    def aroundPlayer(self, playerId, slug, board, window):
        """(entries, the player's own)"""
        raise NotImplementedError

    def playerBests(self, playerId, slug, declarations):
        raise NotImplementedError

    def unlock(self, playerId, slug, achievementId):
        """(newly unlocked, when)"""
        raise NotImplementedError

    def playerUnlocks(self, playerId, slug):
        raise NotImplementedError

    def achievementShares(self, slug):
        """(players, {achievement: count})"""
        raise NotImplementedError
