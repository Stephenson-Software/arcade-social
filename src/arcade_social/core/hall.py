# @author Daniel McCoy Stephenson
"""Who appears in the walkable hall (RFC 0030 §4): only a player who asked to, and only while they are there."""

from arcade_social.core import limits as L
from arcade_social.core.refused import FORBIDDEN, NEEDS_NAME, UNAVAILABLE, Refused, checkLimit

# What one GET returns at most, newest first.
MAX_PEOPLE = 50


class Full(RuntimeError):
    """Too many people are present already."""


class HallRules(object):
    def __init__(self, players, moderation, poses, limits, isOn):
        self.players = players
        self.moderation = moderation
        self.poses = poses
        self.limits = limits
        self.isOn = isOn

    def switchedOff(self):
        """True when ARCADE_SOCIAL_HALL_PRESENCE=off. Every presence call
        then also empties the in-memory table, so nothing lingers."""
        if self.isOn():
            return False
        self.poses.clear()
        return True

    def requireOn(self):
        if self.switchedOff():
            raise Refused(
                UNAVAILABLE, "presence in the arcade hall is switched off", retryAfter=300, disabled=True
            )

    def people(self, layout):
        live = self.poses.snapshot(layout)
        visible = self.players.presenceVisible(playerId for playerId, _ in live)
        people = []
        for playerId, person in live:
            if playerId not in visible:
                # deleted, opted out, renamed away or excluded since it was sent
                self.poses.remove(playerId)
            elif len(people) < MAX_PEOPLE:
                people.append(person)
        return people

    def place(self, username, player, x, z, yaw, cabinet, layout):
        """Record where a player stands. Returns the id others see."""
        if player is None or not player["hall_presence"]:
            raise Refused(FORBIDDEN, 'turn on "Show me in the hall" first', presence="not-opted-in")
        if player["display_name"] is None:
            raise Refused(NEEDS_NAME, "choose a display name first")
        if self.moderation.isExcluded(username):
            self.poses.remove(player["id"])
            raise Refused(FORBIDDEN, "this account cannot appear in the hall", presence="excluded")
        checkLimit(self.limits, L.PRESENCE_POSTS_PER_PLAYER, player["id"])
        try:
            return self.poses.update(player["id"], player["display_name"], x, z, yaw, cabinet, layout)
        except Full:
            raise Refused(UNAVAILABLE, "the hall is full; try again shortly", retryAfter=10)

    def leave(self, player):
        if player is not None:
            self.poses.remove(player["id"])

    def optIn(self, username, player):
        if self.moderation.isExcluded(username):
            raise Refused(FORBIDDEN, "this account cannot appear in the hall", presence="excluded")
        if player["display_name"] is None:
            raise Refused(NEEDS_NAME, "choose a display name first")
        self.players.setHallPresence(player["id"], True)

    def optOut(self, player):
        # Always works, switched off or not: the flag is the player's
        # choice and outlives the switch.
        if player is not None:
            self.players.setHallPresence(player["id"], False)
            self.poses.remove(player["id"])
