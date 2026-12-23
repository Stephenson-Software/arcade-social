# @author Daniel McCoy Stephenson
"""What an operator may take down."""

import re

from arcade_social.core.refused import INVALID, MISSING, Refused

_USERNAME = re.compile(r"^[^/\s]{1,50}$")


def accountName(username):
    username = username.strip().lower()
    if not _USERNAME.match(username):
        raise Refused(INVALID, "not a username")
    return username


class ModerationRules(object):
    def __init__(self, store, players, poses):
        self.store = store
        self.players = players
        self.poses = poses

    def entry(self, entryId):
        found = self.store.entry(entryId)
        if found is None:
            raise Refused(MISSING, "no such entry")
        return found

    def deleteEntry(self, entryId):
        if not self.store.deleteEntry(entryId):
            raise Refused(MISSING, "no such entry")

    def submissionLog(self, slug, board, limit):
        return self.store.submissionLog(slug, board, limit)

    def exclusions(self):
        return self.store.exclusions()

    def exclude(self, username, reason):
        if reason is not None and (not isinstance(reason, str) or len(reason) > 200):
            raise Refused(INVALID, "reason must be a string of at most 200 characters")
        self.store.exclude(username, reason)
        # Out of the hall now, not when their pose expires.
        player = self.players.player(username)
        if player is not None:
            self.poses.remove(player["id"])

    def unexclude(self, username):
        if not self.store.unexclude(username):
            raise Refused(MISSING, "that account is not excluded")

    def deleteLikes(self, username):
        return self.store.deleteLikesOf(username)
