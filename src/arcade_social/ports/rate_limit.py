# @author Daniel McCoy Stephenson
"""The RateLimit port."""


class RateLimit(object):
    """May this happen now?"""

    def hit(self, limit, key):
        """Counts it and answers 0, or the seconds to wait."""
        raise NotImplementedError
