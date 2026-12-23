# @author Daniel McCoy Stephenson
"""The NameBook port."""


class NameBook(object):
    """Saving a display name."""

    def change(self, username, name, key, changeDays, holdDays):
        """None when saved, otherwise a NameProblem."""
        raise NotImplementedError
