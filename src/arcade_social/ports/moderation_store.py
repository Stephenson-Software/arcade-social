# @author Daniel McCoy Stephenson
"""The ModerationStore port."""


class ModerationStore(object):
    """What operators read and take down."""

    def entry(self, entryId):
        raise NotImplementedError

    def deleteEntry(self, entryId):
        """False if there was none."""
        raise NotImplementedError

    def submissionLog(self, slug, board, limit):
        raise NotImplementedError

    def exclude(self, username, reason):
        raise NotImplementedError

    def unexclude(self, username):
        """False if they were not excluded."""
        raise NotImplementedError

    def isExcluded(self, username):
        raise NotImplementedError

    def exclusions(self):
        raise NotImplementedError

    def deleteLikesOf(self, username):
        """How many went."""
        raise NotImplementedError
