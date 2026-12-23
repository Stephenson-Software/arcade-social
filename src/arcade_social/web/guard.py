# @author Daniel McCoy Stephenson
"""The one gate in front of the JSON API: whose page is asking, and may it do this?

Every route goes through `admit` before its own code runs.
"""

from arcade_social import origins, ratelimit
from arcade_social.web.errors import ApiError
from arcade_social.web.routes import (
    ADMIN_READ,
    ADMIN_WRITE,
    HALL_ROUTES,
    PRIVATE,
    PUBLIC,
    WRITE,
    find,
    hallMay,
)
from arcade_social.web.session import signedIn

CLIENT_HEADER = "X-Play-Client"


def admit(request, path):
    """(route name, caller, path groups), or None when a preflight has been answered. Raises ApiError to refuse."""
    caller = request.social.caller(request.headers.get("Origin"))
    credentialed = caller is not None and caller.kind in (origins.GAME, origins.PORTAL, origins.HALL)
    if request.command == "OPTIONS":
        preflight(request, path, caller, credentialed)
        return None
    name, access, groups, allowedMethods = find(request.command, path)
    if name is None:
        if allowedMethods:
            raise ApiError(
                405, "method not allowed", headers=(("Allow", ", ".join(sorted(set(allowedMethods)))),)
            )
        raise ApiError(404, "not found")
    request.cors = [("Vary", "Origin")]
    if access not in (ADMIN_READ, ADMIN_WRITE):
        if credentialed:
            request.cors += [
                ("Access-Control-Allow-Origin", caller.origin),
                ("Access-Control-Allow-Credentials", "true"),
            ]
        elif access == PUBLIC:
            request.cors.append(("Access-Control-Allow-Origin", "*"))
    if access in (PRIVATE, WRITE) and not credentialed:
        raise ApiError(403, "this origin may not use the signed-in API")
    if access in (PRIVATE, WRITE) and caller.kind == origins.HALL and name not in HALL_ROUTES:
        raise ApiError(403, "the arcade hall may not use this endpoint")
    if access in (WRITE, ADMIN_WRITE):
        if name == "apiPresencePost":
            request.limit(ratelimit.PRESENCE_POSTS_PER_IP, request.clientIp())
        else:
            request.limit(ratelimit.API_WRITES_PER_IP, request.clientIp())
        _checkWrite(request, caller, admin=access == ADMIN_WRITE)
    if access in (ADMIN_READ, ADMIN_WRITE):
        origin = request.headers.get("Origin")
        if origin is not None and (caller is None or caller.kind != origins.SERVICE):
            raise ApiError(403, "operator endpoints answer only to this service's own origin")
        username = signedIn(request)
        if not request.social.accounts.isOperator(username):
            raise ApiError(403 if username else 401, "operators only")
    return name, caller, groups


def preflight(request, path, caller, credentialed):
    _, _, _, allowedMethods = find(request.command, path)
    if not allowedMethods:
        raise ApiError(404, "not found")
    requested = (request.headers.get("Access-Control-Request-Method") or "").upper()
    if (
        not credentialed
        or requested not in allowedMethods
        or path.startswith("/v1/admin/")
        or (caller.kind == origins.HALL and not hallMay(requested, path))
    ):
        # No CORS headers: the browser blocks the request.
        request.drain()
        request.send(403, b"", "text/plain; charset=utf-8", (("Vary", "Origin"),))
        return
    request.drain()
    request.send(
        204,
        b"",
        "text/plain; charset=utf-8",
        (
            ("Access-Control-Allow-Origin", caller.origin),
            ("Access-Control-Allow-Credentials", "true"),
            ("Access-Control-Allow-Methods", ", ".join(sorted(set(allowedMethods)))),
            ("Access-Control-Allow-Headers", "Content-Type, " + CLIENT_HEADER),
            ("Access-Control-Max-Age", "600"),
            ("Vary", "Origin"),
        ),
    )


def _checkWrite(request, caller, admin):
    """CSRF for cookie-authenticated writes (RFC 0013 §1): an allowed
    Origin (checked by the caller of this), the JSON content type and
    the custom header - the last two cannot be sent cross-origin
    without a preflight, which only allowed origins pass."""
    if admin and (caller is None or caller.kind != origins.SERVICE):
        raise ApiError(403, "operator writes must come from this service's own origin")
    if request.headers.get(CLIENT_HEADER) != "1":
        raise ApiError(403, "the %s: 1 header is required" % CLIENT_HEADER)
    contentType = (request.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if contentType != "application/json":
        raise ApiError(415, "Content-Type must be application/json")
