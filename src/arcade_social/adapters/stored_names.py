# @author Daniel McCoy Stephenson
"""The NameBook in the main database."""

from arcade_social.core.names import TAKEN, TOO_SOON, NameProblem
from arcade_social.store import NameHeld, NameTaken, NameTooSoon


class StoredNames(object):
    def __init__(self, store):
        self.store = store

    def change(self, username, name, key, changeDays, holdDays):
        try:
            self.store.setDisplayName(username, name, key, changeDays, holdDays)
        except (NameTaken, NameHeld):
            return NameProblem(TAKEN)
        except NameTooSoon as e:
            return NameProblem(TOO_SOON, e.nextChangeAt)
        return None
