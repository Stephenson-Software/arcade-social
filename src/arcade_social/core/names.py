# @author Daniel McCoy Stephenson
"""Why a display name could not be saved."""

TAKEN = "taken"
TOO_SOON = "too-soon"


class NameProblem(object):
    __slots__ = ("kind", "nextChangeAt")

    def __init__(self, kind, nextChangeAt=None):
        self.kind = kind
        self.nextChangeAt = nextChangeAt
