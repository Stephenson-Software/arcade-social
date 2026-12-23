# @author Daniel McCoy Stephenson
"""The PoseBoard port."""


class PoseBoard(object):
    """Who is in the hall now. Never written anywhere."""

    def update(self, playerId, name, x, z, yaw, cabinet, layout):
        """The id others see. Raises core.hall.Full."""
        raise NotImplementedError

    def remove(self, playerId):
        raise NotImplementedError

    def clear(self):
        raise NotImplementedError

    def snapshot(self, layout, limit=None):
        """[(playerId, person)], newest first."""
        raise NotImplementedError
