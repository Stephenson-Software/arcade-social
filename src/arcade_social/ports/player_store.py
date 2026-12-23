# @author Daniel McCoy Stephenson
"""The PlayerStore port."""


class PlayerStore(object):
    """Players: their display name, hall choice and everything held about them. A player is a row, or None."""

    def player(self, username):
        raise NotImplementedError

    def ensurePlayer(self, username):
        """The row, made now if there is none."""
        raise NotImplementedError

    def summary(self, username):
        """Counts for the account page."""
        raise NotImplementedError

    def export(self, username):
        """Everything held, as plain values."""
        raise NotImplementedError

    def deleteGameData(self, playerId, slug):
        """How many rows went."""
        raise NotImplementedError

    def deletePlayer(self, username):
        raise NotImplementedError

    def presenceVisible(self, playerIds):
        """Those who may be shown in the hall."""
        raise NotImplementedError

    def setHallPresence(self, playerId, on):
        raise NotImplementedError
