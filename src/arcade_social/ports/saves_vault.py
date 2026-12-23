# @author Daniel McCoy Stephenson
"""The SavesVault port."""


class SavesVault(object):
    """Cloud save versions of each player and game. The upload rules are in saves.py."""

    def enrolled(self, playerId, slug, store):
        raise NotImplementedError

    def unenroll(self, playerId, slug, store):
        raise NotImplementedError

    def games(self, playerId):
        raise NotImplementedError

    def versions(self, playerId, slug, store, limit=200):
        """Newest first."""
        raise NotImplementedError

    def allVersions(self, playerId, slug, store, pageSize=200):
        """Every one, read a page at a time."""
        raise NotImplementedError

    def pin(self, playerId, slug, store, versionId):
        """False if there is no such version."""
        raise NotImplementedError

    def deleteGame(self, playerId, slug, store):
        """How many went."""
        raise NotImplementedError

    def deletePlayer(self, playerId):
        raise NotImplementedError
