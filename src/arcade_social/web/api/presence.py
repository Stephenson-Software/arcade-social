# @author Daniel McCoy Stephenson
"""Who is in the walkable hall (RFC 0030 §4)."""

import math

from arcade_social import origins, ratelimit
from arcade_social.presence import MAX_COORDINATE
from arcade_social.web.api.lookup import layoutKey
from arcade_social.web.errors import ApiError
from arcade_social.web.patterns import SLUG
from arcade_social.web.session import requirePlayer


def _checkCaller(caller):
    if caller is None or caller.kind not in (origins.HALL, origins.PORTAL):
        raise ApiError(403, "presence answers only the arcade hall and the portal")


def _coordinate(body, name, bound):
    value = body.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ApiError(400, "%s must be a number" % name)
    value = float(value)
    if not math.isfinite(value) or abs(value) > bound:
        raise ApiError(400, "%s must be finite and within ±%g" % (name, bound))
    return value


def apiPresenceList(request, caller):
    _checkCaller(caller)
    social = request.social
    if social.hall.switchedOff():
        layoutKey(request.param("layout"))
        request.json(200, {"people": [], "ttl": social.presence.ttl, "disabled": True})
        return
    people = social.hall.people(layoutKey(request.param("layout")))
    request.json(200, {"people": people, "ttl": social.presence.ttl})


def apiPresencePost(request, caller):
    _checkCaller(caller)
    social = request.social
    social.hall.requireOn()
    body = request.jsonBody(("x", "z", "yaw", "cabinet", "layout"))
    x = _coordinate(body, "x", MAX_COORDINATE)
    z = _coordinate(body, "z", MAX_COORDINATE)
    yaw = _coordinate(body, "yaw", 1000.0)
    layout = layoutKey(body.get("layout"))
    cabinet = body.get("cabinet")
    if cabinet is not None and (
        not isinstance(cabinet, str) or not SLUG.match(cabinet) or social.registry.get(cabinet) is None
    ):
        raise ApiError(400, "cabinet must be null or a game in the registry")
    username, player = requirePlayer(request, create=False)
    presenceId = social.hall.place(username, player, x, z, yaw, cabinet, layout)
    request.json(200, {"ok": True, "ttl": social.presence.ttl, "id": presenceId})


def apiPresenceLeave(request, caller):
    _checkCaller(caller)
    request.jsonBody(())
    # Leaving always works, switched off or not.
    request.social.hall.switchedOff()
    username, player = requirePlayer(request, create=False)
    request.social.hall.leave(player)
    request.json(200, {"ok": True})


def apiPresenceMe(request, caller):
    _checkCaller(caller)
    username, player = requirePlayer(request, create=False)
    answer = {"optedIn": bool(player is not None and player["hall_presence"])}
    if request.social.hall.switchedOff():
        answer["disabled"] = True
    request.json(200, answer)


def apiPresenceOptIn(request, caller):
    _checkCaller(caller)
    request.social.hall.requireOn()
    request.jsonBody(())
    username, player = requirePlayer(request)
    request.limit(ratelimit.API_WRITES_PER_PLAYER, player["id"])
    request.social.hall.optIn(username, player)
    request.json(200, {"optedIn": True})


def apiPresenceOptOut(request, caller):
    _checkCaller(caller)
    request.jsonBody(())
    request.social.hall.switchedOff()
    username, player = requirePlayer(request, create=False)
    request.social.hall.optOut(player)
    request.json(200, {"optedIn": False})
