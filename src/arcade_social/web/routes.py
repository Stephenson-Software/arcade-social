# @author Daniel McCoy Stephenson
"""The JSON API's addresses, and who may use each."""

import re

# Route access levels.
PUBLIC = "public"  # anyone; Access-Control-Allow-Origin: * (or the allowed origin, credentialed)
PRIVATE = "private"  # an allowed origin; reads the signed-in player's own data
WRITE = "write"  # an allowed origin + JSON + X-Play-Client: changes state
ADMIN_READ = "admin-read"  # an operator; never CORS
ADMIN_WRITE = "admin-write"  # an operator, from the service's own origin + JSON + X-Play-Client

ROUTES = (
    ("GET", r"^/v1/session$", "apiSession", PRIVATE),
    ("POST", r"^/v1/signout$", "apiSignOut", WRITE),
    ("POST", r"^/v1/scores/(?P<board>[^/]+)$", "apiScore", WRITE),
    ("POST", r"^/v1/achievements/(?P<achievement>[^/]+)$", "apiUnlock", WRITE),
    ("GET", r"^/v1/games/(?P<slug>[^/]+)/boards$", "apiBoards", PUBLIC),
    ("GET", r"^/v1/games/(?P<slug>[^/]+)/achievements$", "apiAchievements", PUBLIC),
    ("GET", r"^/v1/boards/top$", "apiChampions", PUBLIC),
    ("GET", r"^/v1/boards/(?P<slug>[^/]+)/(?P<board>[^/]+)$", "apiTop", PUBLIC),
    ("GET", r"^/v1/boards/(?P<slug>[^/]+)/(?P<board>[^/]+)/around-me$", "apiAround", PRIVATE),
    ("GET", r"^/v1/me/(?P<slug>[^/]+)$", "apiMe", PRIVATE),
    ("DELETE", r"^/v1/me/(?P<slug>[^/]+)$", "apiDeleteGame", WRITE),
    ("DELETE", r"^/v1/me$", "apiDeleteAll", WRITE),
    ("GET", r"^/v1/likes/counts$", "apiLikeCounts", PUBLIC),
    ("GET", r"^/v1/likes/me$", "apiMyLikes", PRIVATE),
    ("POST", r"^/v1/likes/(?P<slug>[^/]+)$", "apiLike", WRITE),
    ("DELETE", r"^/v1/likes/(?P<slug>[^/]+)$", "apiUnlike", WRITE),
    # hall presence (RFC 0030 §4): in memory only; the hall and the portal only
    ("GET", r"^/v1/presence$", "apiPresenceList", PUBLIC),
    ("POST", r"^/v1/presence$", "apiPresencePost", WRITE),
    ("DELETE", r"^/v1/presence$", "apiPresenceLeave", WRITE),
    ("GET", r"^/v1/presence/me$", "apiPresenceMe", PRIVATE),
    ("POST", r"^/v1/presence/optin$", "apiPresenceOptIn", WRITE),
    ("DELETE", r"^/v1/presence/optin$", "apiPresenceOptOut", WRITE),
    # cloud saves (RFC 0016): the game is always the caller's Origin
    ("GET", r"^/v1/saves/(?P<store>[^/]+)$", "apiSavesStatus", PRIVATE),
    ("PUT", r"^/v1/saves/(?P<store>[^/]+)$", "apiSavesUpload", WRITE),
    ("DELETE", r"^/v1/saves/(?P<store>[^/]+)$", "apiSavesDeleteGame", WRITE),
    ("POST", r"^/v1/saves/(?P<store>[^/]+)/enroll$", "apiSavesEnroll", WRITE),
    ("DELETE", r"^/v1/saves/(?P<store>[^/]+)/enroll$", "apiSavesUnenroll", WRITE),
    ("GET", r"^/v1/saves/(?P<store>[^/]+)/versions$", "apiSavesVersions", PRIVATE),
    ("GET", r"^/v1/saves/(?P<store>[^/]+)/versions/(?P<version>[0-9]{1,18})$", "apiSavesVersion", PRIVATE),
    ("POST", r"^/v1/saves/(?P<store>[^/]+)/versions/(?P<version>[0-9]{1,18})/pin$", "apiSavesPin", WRITE),
    ("GET", r"^/v1/admin/entries/(?P<entry>[0-9]{1,18})$", "adminEntry", ADMIN_READ),
    ("DELETE", r"^/v1/admin/entries/(?P<entry>[0-9]{1,18})$", "adminDeleteEntry", ADMIN_WRITE),
    ("GET", r"^/v1/admin/log/(?P<slug>[^/]+)/(?P<board>[^/]+)$", "adminLog", ADMIN_READ),
    ("GET", r"^/v1/admin/exclusions$", "adminExclusions", ADMIN_READ),
    ("POST", r"^/v1/admin/exclude/(?P<username>[^/]+)$", "adminExclude", ADMIN_WRITE),
    ("DELETE", r"^/v1/admin/exclude/(?P<username>[^/]+)$", "adminUnexclude", ADMIN_WRITE),
    ("DELETE", r"^/v1/admin/likes/(?P<username>[^/]+)$", "adminDeleteLikes", ADMIN_WRITE),
)
# The signed-in routes the walkable hall may use: who is signed in, likes, and
# reading the player's own bests. Everything else signed-in - scores,
# achievements, cloud saves, deleting data - stays with the games and the portal.
HALL_ROUTES = frozenset(
    (
        "apiSession",
        "apiSignOut",
        "apiMyLikes",
        "apiLike",
        "apiUnlike",
        "apiMe",
        "apiAround",
        "apiPresencePost",
        "apiPresenceLeave",
        "apiPresenceMe",
        "apiPresenceOptIn",
        "apiPresenceOptOut",
    )
)
_COMPILED = tuple((method, re.compile(pattern), name, access) for method, pattern, name, access in ROUTES)


def find(method, path):
    """(name, access, groups, the methods this path has); the first three are None when nothing matches."""
    allowedMethods = []
    for routeMethod, pattern, name, access in _COMPILED:
        match = pattern.match(path)
        if match is None:
            continue
        allowedMethods.append(routeMethod)
        if routeMethod == method or (routeMethod == "GET" and method == "HEAD"):
            return name, access, match.groupdict(), allowedMethods
    return None, None, None, allowedMethods


def hallMay(method, path):
    """Whether the walkable hall may send this request."""
    for routeMethod, pattern, name, access in _COMPILED:
        if routeMethod == method and pattern.match(path):
            return access == PUBLIC or name in HALL_ROUTES
    return False
