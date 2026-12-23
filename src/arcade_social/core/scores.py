# @author Daniel McCoy Stephenson
"""Scores and achievements (RFC 0014)."""

import math

from arcade_social.core import limits as L
from arcade_social.core.refused import INVALID, NEEDS_NAME, OUTSIDE_LIMITS, TOO_OFTEN, Refused, checkLimit

MAX_SAFE_INTEGER = 2**53 - 1


def scoreValue(board, value):
    """The number a player sent, as this board stores it."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Refused(INVALID, "value must be a number")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise Refused(INVALID, "value must be finite")
        if board.integer:
            if not value.is_integer():
                raise Refused(INVALID, "this board takes whole numbers")
            value = int(value)
    if isinstance(value, int) and abs(value) > MAX_SAFE_INTEGER:
        # Beyond what a JavaScript number holds exactly, and beyond
        # what SQLite's INTEGER stores without overflow.
        raise Refused(INVALID, "value is out of range")
    return value


class ScoreRules(object):
    def __init__(self, store, limits):
        self.store = store
        self.limits = limits

    def submit(self, player, slug, board, value, run):
        """{best, improved, rank}. A score outside the board's limits is logged, then refused."""
        if player["display_name"] is None:
            raise Refused(NEEDS_NAME, "choose a display name before your scores can go on a leaderboard")
        checkLimit(self.limits, L.API_WRITES_PER_PLAYER, player["id"])
        if value < board.min or value > board.max:
            self.store.logRefused(player["id"], slug, board.id, value, run, "outside min..max")
            raise Refused(
                OUTSIDE_LIMITS, "the value is outside this board's limits", min=board.min, max=board.max
            )
        result = self.store.submitScore(player["id"], slug, board, value, run)
        if result is None:
            message = "this board takes at most %d submissions per player per hour" % board.maxPerHour
            raise Refused(TOO_OFTEN, message, retryAfter=600)
        return result

    def unlock(self, player, slug, achievement):
        """(newly unlocked, when)"""
        checkLimit(self.limits, L.API_WRITES_PER_PLAYER, player["id"])
        checkLimit(self.limits, L.ACHIEVEMENTS_PER_PLAYER, (player["id"], slug))
        return self.store.unlock(player["id"], slug, achievement.id)

    def top(self, slug, board, limit):
        return self.store.top(slug, board, limit)

    def around(self, player, slug, board, window):
        return self.store.aroundPlayer(player["id"], slug, board, window) if player else ([], None)

    def champions(self, games, boardsOf):
        """(slug, board, its first entry or None) for every declared board of every game arcade serves."""
        champions = self.store.champions()
        for game in games:
            declarations = boardsOf.get(game.slug)
            for board in declarations.listBoards() if declarations else []:
                yield game.slug, board, champions.get((game.slug, board.id), {}).get(board.order)

    def achievements(self, slug, declarations):
        """(players, the game's achievements with the share who have each). A hidden one keeps its secret."""
        players, counts = self.store.achievementShares(slug)
        listed = []
        for achievement in declarations.listAchievements() if declarations else []:
            count = counts.get(achievement.id, 0)
            listed.append(
                {
                    "id": achievement.id,
                    "title": "Hidden achievement" if achievement.hidden else achievement.title,
                    "description": None if achievement.hidden else achievement.description,
                    "hidden": achievement.hidden,
                    "players": count,
                    "percent": round(100.0 * count / players, 1) if players else 0.0,
                }
            )
        return players, listed

    def mine(self, player, slug, declarations):
        """(bests, unlocked achievements) of one player in one game."""
        if not player:
            return [], []
        unlocks = self.store.playerUnlocks(player["id"], slug)
        for unlock in unlocks:
            declared = declarations.achievement(unlock["achievement"]) if declarations else None
            unlock["title"] = declared.title if declared else unlock["achievement"]
            unlock["description"] = declared.description if declared else None
        return self.store.playerBests(player["id"], slug, declarations), unlocks
