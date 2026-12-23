# @author Daniel McCoy Stephenson
"""The JSON API: every request passes guard.admit, then runs the function its route names."""

from arcade_social.core.refused import Refused
from arcade_social.web.api import achievements, admin, likes, players, presence, saves, scores
from arcade_social.web.errors import asApiError
from arcade_social.web.guard import admit
from arcade_social.web.routes import ROUTES

_AREAS = (players, scores, achievements, likes, presence, saves, admin)


def _handler(name):
    found = [getattr(area, name) for area in _AREAS if hasattr(area, name)]
    if len(found) != 1:
        raise LookupError("%d functions are called %s" % (len(found), name))
    return found[0]


HANDLERS = dict((name, _handler(name)) for _, _, name, _ in ROUTES)


def answer(request, path):
    admitted = admit(request, path)
    if admitted is None:
        return
    name, caller, groups = admitted
    try:
        HANDLERS[name](request, caller, **groups)
    except Refused as e:
        raise asApiError(e, request.config.publicUrl)
