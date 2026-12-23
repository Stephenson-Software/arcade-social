# @author Daniel McCoy Stephenson
"""The arcade-social HTTP server.

One host, api.play.danielstephenson.dev, answers two kinds of request:

  pages  /signin /register /welcome /account ... - HTML on the service's own
         origin; the only place a password is typed (RFC 0013 §1)
  API    /v1/...  - JSON, called with credentialed CORS by the portal and by
         game pages (RFC 0013 §1-§2, RFC 0014 §3, RFC 0015 §2)

plus /healthz and /version.json ({"version": "<arcade_social.__version__>"}).

Sign-in proxies to UserAuth and keeps its tokens in two host-only cookies,
`__Host-play_at` (access JWT) and `__Host-play_rt` (refresh token), both
Secure, HttpOnly, SameSite=Lax, Path=/, no Domain. No page script can read
them, and no other host - no game, not the portal - is ever sent them.

Who may do what is decided by the request's Origin (origins.py), never by a
slug a page sends. Writes made with the cookie must also carry
`Content-Type: application/json` and `X-Play-Client: 1`, which forces a CORS
preflight, and an allowed Origin; a write without Origin is refused. The
sign-in forms carry their own CSRF token (double-submit, `__Host-play_csrf`)
and must come from the service's own origin.
"""

import datetime
import hmac
import http.server
import json
import math
import re
import secrets
import shutil
import tempfile
import threading
import time
import traceback
import types
from urllib.parse import parse_qs, unquote, urlencode, urlparse, urlunparse

from arcade_social import __version__, activity, config as configModule, displaynames, numbers, origins, pages, ratelimit
from arcade_social import presence as presenceModule
from arcade_social import saves as savesModule
from arcade_social.saves_store import SavesStore
from arcade_social.store import NameHeld, NameTaken, NameTooSoon, Store
from arcade_social.userauth import Busy, Conflict, Invalid, Rejected, Unavailable, UserAuthClient

ACCESS_COOKIE = "__Host-play_at"
REFRESH_COOKIE = "__Host-play_rt"
CSRF_COOKIE = "__Host-play_csrf"
CLIENT_HEADER = "X-Play-Client"
MAX_JSON_BYTES = 16 * 1024
MAX_FORM_BYTES = 8 * 1024
MAX_SAFE_INTEGER = 2**53 - 1
NOT_VERIFIED = "Scores are reported by players' browsers and are not verified."
_COOKIE_VALUE = re.compile(r"^[A-Za-z0-9._~+/=-]{1,4096}$")
_SLUG = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
_ID = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
_RUN = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_USERNAME = re.compile(r"^[^/\s]{1,50}$")
_STORE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_LAYOUT = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
# Room in an upload body for the fields around the save file itself.
UPLOAD_OVERHEAD_BYTES = 64 * 1024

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

log = configModule.log


class ApiError(Exception):
    def __init__(self, status, message, headers=(), **extra):
        super().__init__(message)
        self.status = status
        self.message = message
        self.headers = tuple(headers)
        self.extra = extra


class Social(object):
    """The state one server process shares across requests."""

    def __init__(self, config, store=None, userauth=None, limiter=None, clock=time.time, savesStore=None):
        self.config = config
        self.registryHolder = configModule.registryHolder(config)
        self.boardsHolder = configModule.boardsHolder(config)
        self.savesHolder = configModule.savesHolder(config)
        self.store = store if store is not None else Store(config.databasePath)
        # Opened (and migrated) whatever ARCADE_SOCIAL_SAVES says, so a
        # player's deletion always reaches their cloud saves (RFC 0016 §8).
        self.savesStore = savesStore if savesStore is not None else SavesStore(config.savesDatabasePath)
        self.saves = savesModule.Saves(
            self.savesStore,
            savesModule.Policy(
                config.savesMode, config.savesAccounts, config.savesPlayerMaxBytes, config.savesDatabaseMaxBytes
            ),
            self.savesHolder,
        )
        self.userauth = (
            userauth
            if userauth is not None
            else UserAuthClient(
                config.userauthUrl,
                timeout=config.userauthTimeout,
                cacheSeconds=config.validateCacheSeconds,
                forwardClientIp=config.forwardClientIp,
            )
        )
        self.limiter = limiter if limiter is not None else ratelimit.RateLimiter(clock)
        self.clock = clock
        # Live hall poses: this process's memory only, never written anywhere.
        self.presence = presenceModule.Presence()

    @property
    def registry(self):
        return self.registryHolder.value

    @property
    def boards(self):
        return self.boardsHolder.value

    def caller(self, origin):
        config = self.config
        return origins.classify(
            origin, self.registry, config.gameDomain, config.portalOrigin, config.serviceOrigin, config.hallOrigins
        )

    def safeReturn(self, raw):
        """The URL to send a player back to after signing in: an https URL on
        the portal, a game, a hall origin or this service, or the default. Never anything
        else, so the sign-in page cannot be used as an open redirect."""
        default = self.config.defaultReturn
        if not raw or len(raw) > 2048 or any(character in raw for character in "\\\r\n\t "):
            return default
        try:
            parsed = urlparse(raw)
            port = parsed.port
        except ValueError:
            return default
        if parsed.scheme != "https" or parsed.username or parsed.password or port is not None:
            return default
        host = parsed.hostname or ""
        if parsed.netloc != host or (parsed.path and not parsed.path.startswith("/")):
            return default
        if self.caller("https://" + host) is None:
            return default
        return urlunparse(("https", host, parsed.path or "/", "", parsed.query, parsed.fragment))

    def formTargets(self):
        config = self.config
        return origins.returnOrigins(self.registry, config.gameDomain, config.portalOrigin, config.hallOrigins)

    def isOperator(self, username):
        return username is not None and username in self.config.operators

    def deletePlayer(self, username):
        """Everything held about an account, in both files. The saves file
        goes first, in its own transaction, so a failure between the two
        leaves the player row - and so the saves - still deletable (RFC 0016
        §8), never orphaned saves without a player to find them by."""
        player = self.store.player(username)
        if player is not None:
            self.presence.remove(player["id"])
            self.savesStore.deletePlayer(player["id"])
        return self.store.deletePlayer(username)

    def forgetPresence(self, username):
        """Take an account out of the hall now (exclusion)."""
        player = self.store.player(username)
        if player is not None:
            self.presence.remove(player["id"])

    def maintain(self):
        removed = self.store.pruneLog(self.config.logRetentionDays)
        if removed:
            log("pruned %d score submission(s) older than %d days" % (removed, self.config.logRetentionDays))


def _iso(millis):
    if millis is None:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(millis / 1000.0))


# An export larger than this is spooled to a temporary file, not kept in memory.
EXPORT_SPOOL_BYTES = 4 * 1024 * 1024


def _writeJson(out, value, level=0):
    """Write value to the binary file out as json.dumps(value, indent=2,
    sort_keys=True) would, except that a generator is written as a list
    item by item, so a long list never has to be built in memory."""
    if isinstance(value, dict) and value:
        out.write(b"{")
        for index, key in enumerate(sorted(value)):
            out.write(b"," if index else b"")
            out.write(("\n" + "  " * (level + 1) + json.dumps(key) + ": ").encode("utf-8"))
            _writeJson(out, value[key], level + 1)
        out.write(("\n" + "  " * level + "}").encode("utf-8"))
    elif isinstance(value, (list, tuple, types.GeneratorType)):
        empty = True
        for item in value:
            out.write(b"[" if empty else b",")
            out.write(("\n" + "  " * (level + 1)).encode("utf-8"))
            _writeJson(out, item, level + 1)
            empty = False
        out.write(b"[]" if empty else ("\n" + "  " * level + "]").encode("utf-8"))
    else:
        out.write(json.dumps(value, sort_keys=True).encode("utf-8"))


def _day(millis):
    return time.strftime("%d %B %Y", time.gmtime(millis / 1000.0)).lstrip("0")


def _readableRefusal(message):
    """UserAuth's validation message ("field: message; ...") as sentences,
    without a field name the message already starts with."""
    parts = []
    for part in message.split("; "):
        field, separator, rest = part.partition(": ")
        if separator and rest.lower().startswith(field.lower()):
            part = rest
        parts.append(part[:1].upper() + part[1:])
    return "; ".join(parts)


def _rejectConstant(name):
    raise ValueError("%s is not allowed" % name)


def makeHandler(social):
    config = social.config

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "arcade-social/" + __version__
        sys_version = ""
        protocol_version = "HTTP/1.1"
        # A client that stops sending mid-request frees its thread after this.
        timeout = 30

        # --- plumbing -------------------------------------------------------------

        def log_message(self, *args):
            pass  # no access log: it would hold IP addresses

        def do_GET(self):
            self._dispatch()

        def do_HEAD(self):
            self._dispatch()

        def do_POST(self):
            self._dispatch()

        def do_DELETE(self):
            self._dispatch()

        def do_PUT(self):
            self._dispatch()

        def do_PATCH(self):
            self._dispatch()

        def do_OPTIONS(self):
            self._dispatch()

        def _dispatch(self):
            # Reset per request: one handler serves a whole keep-alive connection.
            self._outCookies = []
            self._cors = []
            self._session = None
            self._sessionKnown = False
            self._bodyRead = False
            self._csrfToken = None
            try:
                path = unquote(urlparse(self.path).path)
                if path == "/healthz" and self.command in ("GET", "HEAD"):
                    self._send(200, b"ok\n", "text/plain; charset=utf-8")
                elif path == "/version.json" and self.command in ("GET", "HEAD"):
                    # The version of the code this process runs, so a deploy can
                    # be verified by the version it reports. No sign-in needed.
                    body = json.dumps({"version": __version__}).encode("utf-8")
                    self._send(200, body, "application/json", (("Cache-Control", "no-store"),))
                elif path.startswith("/v1/") or path == "/v1":
                    self._api(path)
                else:
                    self._pages(path)
            except ApiError as e:
                self._drain()
                payload = {"error": e.message}
                payload.update(e.extra)
                self._json(e.status, payload, headers=e.headers)
            except Unavailable as e:
                log("UserAuth unavailable: %s" % e)
                self._drain()
                if self.path.startswith("/v1"):
                    self._json(503, {"error": "sign-in is unavailable right now; try again shortly"})
                else:
                    self._html(
                        503,
                        pages.message(
                            "Sign-in is unavailable",
                            "Please try again in a minute.",
                            config.defaultReturn,
                            "Back to the games",
                        ),
                    )
            except Exception:
                log("unhandled error on %s %s:\n%s" % (self.command, self.path.split("?")[0], traceback.format_exc()))
                self.close_connection = True
                try:
                    self._json(500, {"error": "internal error"})
                except Exception:
                    pass

        def _send(self, status, body, contentType, headers=()):
            self._sendHeaders(status, len(body), contentType, headers)
            if self.command != "HEAD":
                self.wfile.write(body)

        def _sendFile(self, status, source, length, contentType, headers=()):
            """_send for a body in a binary file of known length, copied in chunks."""
            self._sendHeaders(status, length, contentType, headers)
            if self.command != "HEAD":
                shutil.copyfileobj(source, self.wfile, 64 * 1024)

        def _sendHeaders(self, status, length, contentType, headers):
            self.send_response(status)
            self.send_header("Content-Type", contentType)
            self.send_header("Content-Length", str(length))
            self.send_header("X-Content-Type-Options", "nosniff")
            for name, value in self._cors:
                self.send_header(name, value)
            for name, value in headers:
                self.send_header(name, value)
            for cookie in self._outCookies:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()

        def _json(self, status, payload, headers=(), cache="no-store"):
            body = (json.dumps(payload, sort_keys=True) + "\n").encode("utf-8")
            self._send(status, body, "application/json", tuple(headers) + (("Cache-Control", cache),))

        def _html(self, status, body, headers=()):
            self._send(
                status,
                body,
                "text/html; charset=utf-8",
                tuple(headers)
                + (
                    ("Content-Security-Policy", pages.csp(social.formTargets())),
                    ("X-Frame-Options", "DENY"),
                    # same-origin, not no-referrer: under no-referrer a browser
                    # sends "Origin: null" with the page's own form POSTs, and
                    # the form check (which needs this origin) would refuse them.
                    ("Referrer-Policy", "same-origin"),
                    ("Cache-Control", "no-store"),
                ),
            )

        def _redirect(self, location, status=303):
            self._send(status, b"", "text/plain; charset=utf-8", (("Location", location), ("Cache-Control", "no-store")))

        def _query(self):
            return parse_qs(urlparse(self.path).query, keep_blank_values=True)

        def _param(self, name, default=None):
            values = self._query().get(name)
            return values[0] if values else default

        def _contentLength(self):
            if self.headers.get("Transfer-Encoding"):
                self.close_connection = True
                raise ApiError(411, "Content-Length is required")
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                self.close_connection = True
                raise ApiError(400, "bad Content-Length")
            if length < 0:
                self.close_connection = True
                raise ApiError(400, "bad Content-Length")
            return length

        def _readBody(self, limit):
            length = self._contentLength()
            if length > limit:
                self.close_connection = True
                raise ApiError(413, "the body is larger than %d bytes" % limit)
            self._bodyRead = True
            return self.rfile.read(length) if length else b""

        def _drain(self):
            if self._bodyRead:
                return
            self._bodyRead = True
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                self.close_connection = True
                return
            if 0 < length <= 64 * 1024:
                self.rfile.read(length)
            elif length:
                self.close_connection = True

        def _clientIp(self):
            if config.trustForwardedFor:
                forwarded = self.headers.get("X-Forwarded-For") or ""
                # The right-most entry is the one the trusted proxy (Traefik)
                # added; anything to its left is client-supplied.
                last = forwarded.split(",")[-1].strip()
                if last:
                    return last
            return self.client_address[0]

        def _limit(self, limit, key):
            wait = social.limiter.hit(limit, key)
            if wait:
                raise ApiError(429, "too many requests; try again later", headers=(("Retry-After", str(wait)),))

        # --- cookies and the session ---------------------------------------------------

        def _cookie(self, name):
            for part in (self.headers.get("Cookie") or "").split(";"):
                key, _, value = part.strip().partition("=")
                if key == name:
                    value = value.strip()
                    return value if _COOKIE_VALUE.match(value) else None
            return None

        def _setCookie(self, name, value, maxAge, sameSite="Lax"):
            # Host-only (no Domain), so only this host is ever sent it; the
            # __Host- prefix makes browsers enforce exactly that, plus Secure
            # and Path=/.
            cookie = "%s=%s; Path=/; Secure; HttpOnly; SameSite=%s" % (name, value, sameSite)
            if maxAge is not None:
                cookie += "; Max-Age=%d" % maxAge
            self._outCookies = [existing for existing in self._outCookies if not existing.startswith(name + "=")]
            self._outCookies.append(cookie)

        def _setAuthCookies(self, tokens):
            if not _COOKIE_VALUE.match(tokens.access) or not _COOKIE_VALUE.match(tokens.refresh):
                raise Unavailable("UserAuth returned a token that cannot be a cookie value")
            accessAge = max(1, int(tokens.expiresAt - social.clock()))
            self._setCookie(ACCESS_COOKIE, tokens.access, accessAge)
            self._setCookie(REFRESH_COOKIE, tokens.refresh, config.refreshDays * 86400)

        def _clearAuthCookies(self):
            self._setCookie(ACCESS_COOKIE, "", 0)
            self._setCookie(REFRESH_COOKIE, "", 0)

        def _signedIn(self):
            """The signed-in UserAuth username, or None. Refreshes an expired
            access token with the refresh cookie (setting new cookies on this
            response) and clears cookies UserAuth no longer accepts."""
            if self._sessionKnown:
                return self._session
            username = None
            access = self._cookie(ACCESS_COOKIE)
            refresh = self._cookie(REFRESH_COOKIE)
            if access:
                username = social.userauth.validate(access)
            if username is None and refresh:
                try:
                    tokens = social.userauth.refresh(refresh, clientIp=self._clientIp())
                    self._setAuthCookies(tokens)
                    username = tokens.username
                except (Rejected, Invalid):
                    self._clearAuthCookies()
                except Busy:
                    # UserAuth's shared limit: signed out for this request only.
                    pass
            elif username is None and access:
                self._clearAuthCookies()
            self._session = username
            self._sessionKnown = True
            return username

        def _requirePlayer(self, create=True):
            """(username, player row) for a signed-in caller, or a 401. With
            create=False (reads) the row may be None: a read never writes."""
            username = self._signedIn()
            if username is None:
                raise ApiError(401, "sign in required", signIn=config.publicUrl + "/signin")
            if not create:
                return username, social.store.player(username)
            return username, social.store.ensurePlayer(username)

        # --- API ------------------------------------------------------------------

        def _route(self, path):
            allowedMethods = []
            for method, pattern, name, access in _COMPILED:
                match = pattern.match(path)
                if match is None:
                    continue
                allowedMethods.append(method)
                if method == self.command or (method == "GET" and self.command == "HEAD"):
                    return name, access, match.groupdict(), allowedMethods
            return None, None, None, allowedMethods

        def _api(self, path):
            caller = social.caller(self.headers.get("Origin"))
            credentialed = caller is not None and caller.kind in (origins.GAME, origins.PORTAL, origins.HALL)
            if self.command == "OPTIONS":
                self._preflight(path, caller, credentialed)
                return
            name, access, groups, allowedMethods = self._route(path)
            if name is None:
                if allowedMethods:
                    raise ApiError(405, "method not allowed", headers=(("Allow", ", ".join(sorted(set(allowedMethods)))),))
                raise ApiError(404, "not found")
            self._cors = [("Vary", "Origin")]
            if access not in (ADMIN_READ, ADMIN_WRITE):
                if credentialed:
                    self._cors += [
                        ("Access-Control-Allow-Origin", caller.origin),
                        ("Access-Control-Allow-Credentials", "true"),
                    ]
                elif access == PUBLIC:
                    self._cors.append(("Access-Control-Allow-Origin", "*"))
            if access in (PRIVATE, WRITE) and not credentialed:
                raise ApiError(403, "this origin may not use the signed-in API")
            if access in (PRIVATE, WRITE) and caller.kind == origins.HALL and name not in HALL_ROUTES:
                raise ApiError(403, "the arcade hall may not use this endpoint")
            if access in (WRITE, ADMIN_WRITE):
                if name == "apiPresencePost":
                    self._limit(ratelimit.PRESENCE_POSTS_PER_IP, self._clientIp())
                else:
                    self._limit(ratelimit.API_WRITES_PER_IP, self._clientIp())
                self._writeGuard(caller, admin=access == ADMIN_WRITE)
            if access in (ADMIN_READ, ADMIN_WRITE):
                origin = self.headers.get("Origin")
                if origin is not None and (caller is None or caller.kind != origins.SERVICE):
                    raise ApiError(403, "operator endpoints answer only to this service's own origin")
                username = self._signedIn()
                if not social.isOperator(username):
                    raise ApiError(403 if username else 401, "operators only")
            getattr(self, name)(caller, **groups)

        def _preflight(self, path, caller, credentialed):
            _, _, _, allowedMethods = self._route(path)
            if not allowedMethods:
                raise ApiError(404, "not found")
            requested = (self.headers.get("Access-Control-Request-Method") or "").upper()
            if not credentialed or requested not in allowedMethods or path.startswith("/v1/admin/") or (
                caller.kind == origins.HALL and not self._hallMay(path, requested)
            ):
                # No CORS headers: the browser blocks the request.
                self._drain()
                self._send(403, b"", "text/plain; charset=utf-8", (("Vary", "Origin"),))
                return
            self._drain()
            self._send(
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

        def _hallMay(self, path, method):
            for routeMethod, pattern, name, access in _COMPILED:
                if routeMethod == method and pattern.match(path):
                    return access == PUBLIC or name in HALL_ROUTES
            return False

        def _writeGuard(self, caller, admin):
            """CSRF for cookie-authenticated writes (RFC 0013 §1): an allowed
            Origin (checked by the caller of this), the JSON content type and
            the custom header - the last two cannot be sent cross-origin
            without a preflight, which only allowed origins pass."""
            if admin and (caller is None or caller.kind != origins.SERVICE):
                raise ApiError(403, "operator writes must come from this service's own origin")
            if self.headers.get(CLIENT_HEADER) != "1":
                raise ApiError(403, "the %s: 1 header is required" % CLIENT_HEADER)
            contentType = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if contentType != "application/json":
                raise ApiError(415, "Content-Type must be application/json")

        def _jsonBody(self, allowed):
            raw = self._readBody(MAX_JSON_BYTES)
            if not raw.strip():
                return {}
            try:
                payload = json.loads(raw.decode("utf-8"), parse_constant=_rejectConstant)
            except (ValueError, UnicodeError):
                raise ApiError(400, "the body is not valid JSON")
            if not isinstance(payload, dict):
                raise ApiError(400, "the body must be a JSON object")
            unknown = sorted(set(payload) - set(allowed))
            if unknown:
                raise ApiError(400, "unknown field(s): %s" % ", ".join(unknown))
            return payload

        def _gameCaller(self, caller, what):
            if caller.kind != origins.GAME:
                raise ApiError(403, "%s come only from the game's own page" % what)
            return caller.slug

        def _slugFor(self, caller, slug):
            """A slug named in the path: a game's page may name only its own."""
            if not _SLUG.match(slug):
                raise ApiError(404, "no such game")
            if caller.kind == origins.GAME and caller.slug != slug:
                raise ApiError(403, "a game's page may act only for its own game")
            return slug

        def _declarations(self, slug):
            if not _SLUG.match(slug):
                raise ApiError(404, "no such game")
            declarations = social.boards.get(slug)
            if declarations is None:
                raise ApiError(404, "%s declares no boards or achievements" % slug)
            return declarations

        def _listedDeclarations(self, slug):
            """For the public listings: a game in arcade's registry that
            declares nothing has empty lists (200), so a page can ask "does
            this game have boards?" without a 404 for the common answer "no".
            A slug arcade does not serve is still a 404."""
            if not _SLUG.match(slug):
                raise ApiError(404, "no such game")
            declarations = social.boards.get(slug)
            if declarations is None and social.registry.get(slug) is None:
                raise ApiError(404, "no such game")
            return declarations

        def _board(self, slug, boardId):
            board = self._declarations(slug).board(boardId) if _ID.match(boardId) else None
            if board is None:
                raise ApiError(404, "no such board")
            return board

        def _value(self, board, value):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ApiError(400, "value must be a number")
            if isinstance(value, float):
                if not math.isfinite(value):
                    raise ApiError(400, "value must be finite")
                if board.integer:
                    if not value.is_integer():
                        raise ApiError(400, "this board takes whole numbers")
                    value = int(value)
            if isinstance(value, int) and abs(value) > MAX_SAFE_INTEGER:
                # Beyond what a JavaScript number holds exactly, and beyond
                # what SQLite's INTEGER stores without overflow.
                raise ApiError(400, "value is out of range")
            return value

        def _notice(self, payload):
            payload["verified"] = False
            payload["notice"] = NOT_VERIFIED
            return payload

        # session

        def apiSession(self, caller):
            username = self._signedIn()
            player = social.store.player(username) if username else None
            self._json(
                200,
                {
                    "signedIn": username is not None,
                    "displayName": player["display_name"] if player is not None else None,
                    "needsDisplayName": username is not None and (player is None or player["display_name"] is None),
                    "signInUrl": config.publicUrl + "/signin",
                    "accountUrl": config.publicUrl + "/account",
                },
            )

        def apiSignOut(self, caller):
            self._jsonBody(())
            self._signOut()
            self._json(200, {"signedIn": False})

        def _signOut(self):
            access = self._cookie(ACCESS_COOKIE)
            refresh = self._cookie(REFRESH_COOKIE)
            if not access and refresh:
                # Revoke the session even when the access token has lapsed.
                try:
                    access = social.userauth.refresh(refresh, clientIp=self._clientIp()).access
                except (Rejected, Invalid, Busy, Unavailable):
                    access = None
            if access:
                social.userauth.logout(access)
            self._clearAuthCookies()
            self._session = None
            self._sessionKnown = True

        # scores and achievements (RFC 0014)

        def apiScore(self, caller, board):
            slug = self._gameCaller(caller, "scores")
            declared = self._board(slug, board)
            body = self._jsonBody(("value", "run"))
            if "value" not in body:
                raise ApiError(400, "value is required")
            value = self._value(declared, body["value"])
            run = body.get("run")
            if run is not None and (not isinstance(run, str) or not _RUN.match(run)):
                raise ApiError(400, "run must be 1-64 characters of letters, digits and . _ : -")
            username, player = self._requirePlayer()
            if player["display_name"] is None:
                raise ApiError(
                    409,
                    "choose a display name before your scores can go on a leaderboard",
                    welcome=config.publicUrl + "/welcome",
                )
            self._limit(ratelimit.API_WRITES_PER_PLAYER, player["id"])
            if value < declared.min or value > declared.max:
                social.store.logRefused(player["id"], slug, declared.id, value, run, "outside min..max")
                raise ApiError(422, "the value is outside this board's limits", min=declared.min, max=declared.max)
            result = social.store.submitScore(player["id"], slug, declared, value, run)
            if result is None:
                raise ApiError(
                    429,
                    "this board takes at most %d submissions per player per hour" % declared.maxPerHour,
                    headers=(("Retry-After", "600"),),
                )
            self._json(
                200,
                self._notice(
                    {
                        "slug": slug,
                        "board": declared.id,
                        "best": result["best"],
                        "improved": result["improved"],
                        "rank": result["rank"],
                    }
                ),
            )

        def apiUnlock(self, caller, achievement):
            slug = self._gameCaller(caller, "achievements")
            declared = self._declarations(slug).achievement(achievement) if _ID.match(achievement) else None
            if declared is None:
                raise ApiError(404, "no such achievement")
            self._jsonBody(())
            username, player = self._requirePlayer()
            self._limit(ratelimit.API_WRITES_PER_PLAYER, player["id"])
            self._limit(ratelimit.ACHIEVEMENTS_PER_PLAYER, (player["id"], slug))
            newly, unlockedAt = social.store.unlock(player["id"], slug, declared.id)
            self._json(
                200,
                self._notice(
                    {
                        "slug": slug,
                        "achievement": declared.id,
                        "unlocked": True,
                        "newlyUnlocked": newly,
                        "unlockedAt": _iso(unlockedAt),
                    }
                ),
            )

        def apiBoards(self, caller, slug):
            declarations = self._listedDeclarations(slug)
            boards = [board.describe() for board in declarations.listBoards()] if declarations else []
            self._json(
                200,
                self._notice({"slug": slug, "boards": boards}),
                cache="public, max-age=60",
            )

        def _entries(self, entries):
            for entry in entries:
                entry["achievedAt"] = _iso(entry["achievedAt"])
            return entries

        def _intParam(self, name, default, low, high):
            raw = self._param(name)
            if raw is None:
                return default
            if not raw.isdigit() or not low <= int(raw) <= high:
                raise ApiError(400, "%s must be a whole number from %d to %d" % (name, low, high))
            return int(raw)

        def apiTop(self, caller, slug, board):
            declared = self._board(slug, board)
            limit = self._intParam("limit", 10, 1, 100)
            entries, total = social.store.top(slug, declared, limit)
            self._json(
                200,
                self._notice(
                    {"slug": slug, "board": declared.describe(), "entries": self._entries(entries), "total": total}
                ),
                cache="public, max-age=15",
            )

        def apiChampions(self, caller):
            """Every declared board of every game arcade serves, with its #1
            entry or null: what the hall's Hall of Fame shows, in one request
            and one query instead of one per game and one per board."""
            champions = social.store.champions()
            listed = []
            for game in social.registry:
                declarations = social.boards.get(game.slug)
                for declared in declarations.listBoards() if declarations else []:
                    entry = champions.get((game.slug, declared.id), {}).get(declared.order)
                    if entry is not None:
                        entry["achievedAt"] = _iso(entry["achievedAt"])
                    listed.append({"slug": game.slug, "board": declared.describe(), "top": entry})
            self._json(200, self._notice({"boards": listed}), cache="public, max-age=60")

        def apiAround(self, caller, slug, board):
            slug = self._slugFor(caller, slug)
            declared = self._board(slug, board)
            window = self._intParam("window", 5, 1, 25)
            username, player = self._requirePlayer(create=False)
            entries, mine = social.store.aroundPlayer(player["id"], slug, declared, window) if player else ([], None)
            self._json(
                200,
                self._notice(
                    {"slug": slug, "board": declared.describe(), "entries": self._entries(entries), "me": mine}
                ),
            )

        def apiAchievements(self, caller, slug):
            declarations = self._listedDeclarations(slug)
            players, counts = social.store.achievementShares(slug)
            listed = []
            for achievement in declarations.listAchievements() if declarations else []:
                count = counts.get(achievement.id, 0)
                listed.append(
                    {
                        "id": achievement.id,
                        "title": "Hidden achievement" if achievement.hidden else achievement.title,
                        "description": None if achievement.hidden else achievement.description,
                        "hidden": achievement.hidden,
                        "players": count,
                        "percent": round(100.0 * count / players, 1) if players else 0.0,
                    }
                )
            self._json(
                200,
                self._notice({"slug": slug, "players": players, "achievements": listed}),
                cache="public, max-age=60",
            )

        def apiMe(self, caller, slug):
            slug = self._slugFor(caller, slug)
            username, player = self._requirePlayer(create=False)
            declarations = social.boards.get(slug)
            unlocks = social.store.playerUnlocks(player["id"], slug) if player else []
            for unlock in unlocks:
                declared = declarations.achievement(unlock["achievement"]) if declarations else None
                unlock["title"] = declared.title if declared else unlock["achievement"]
                unlock["description"] = declared.description if declared else None
                unlock["unlockedAt"] = _iso(unlock["unlockedAt"])
            bests = social.store.playerBests(player["id"], slug, declarations) if player else []
            for best in bests:
                best["achievedAt"] = _iso(best["achievedAt"])
            self._json(
                200,
                self._notice(
                    {
                        "slug": slug,
                        "displayName": player["display_name"] if player else None,
                        "bests": bests,
                        "achievements": unlocks,
                    }
                ),
            )

        def apiDeleteGame(self, caller, slug):
            slug = self._slugFor(caller, slug)
            self._jsonBody(())
            username, player = self._requirePlayer(create=False)
            removed = social.store.deleteGameData(player["id"], slug) if player else 0
            self._json(200, {"slug": slug, "deleted": removed})

        def apiDeleteAll(self, caller):
            body = self._jsonBody(("confirm",))
            if body.get("confirm") != "delete":
                raise ApiError(400, 'send {"confirm": "delete"} to delete all of your data')
            username = self._signedIn()
            if username is None:
                raise ApiError(401, "sign in required", signIn=config.publicUrl + "/signin")
            deleted = social.deletePlayer(username)
            log("a player deleted their data")
            self._json(200, {"deleted": deleted})

        # likes (RFC 0015)

        def apiLike(self, caller, slug):
            slug = self._slugFor(caller, slug)
            if social.registry.get(slug) is None:
                raise ApiError(404, "no such game")
            self._jsonBody(())
            username, player = self._requirePlayer()
            self._limit(ratelimit.API_WRITES_PER_PLAYER, player["id"])
            self._json(200, {"slug": slug, "count": social.store.like(player["id"], slug), "liked": True})

        def apiUnlike(self, caller, slug):
            # No registry check: a like on a game that has left the registry
            # can still be removed (RFC 0015 §1).
            slug = self._slugFor(caller, slug)
            self._jsonBody(())
            username, player = self._requirePlayer(create=False)
            if player is not None:
                self._limit(ratelimit.API_WRITES_PER_PLAYER, player["id"])
                count = social.store.unlike(player["id"], slug)
            else:
                count = social.store.likeCounts().get(slug, 0)
            self._json(200, {"slug": slug, "count": count, "liked": False})

        def apiLikeCounts(self, caller):
            registry = social.registry
            counts = social.store.likeCounts()
            self._json(
                200,
                dict((slug, count) for slug, count in counts.items() if registry.get(slug) is not None),
                cache="public, max-age=15",
            )

        def apiMyLikes(self, caller):
            username = self._signedIn()
            if username is None:
                raise ApiError(401, "sign in required", signIn=config.publicUrl + "/signin")
            player = social.store.player(username)
            self._json(200, social.store.likedBy(player["id"]) if player is not None else [])

        # hall presence (RFC 0030 §4)

        def _presenceCaller(self, caller):
            if caller is None or caller.kind not in (origins.HALL, origins.PORTAL):
                raise ApiError(403, "presence answers only the arcade hall and the portal")

        def _coordinate(self, body, name, bound):
            value = body.get(name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ApiError(400, "%s must be a number" % name)
            value = float(value)
            if not math.isfinite(value) or (bound is not None and abs(value) > bound):
                raise ApiError(
                    400, "%s must be finite" % name + ("" if bound is None else " and within ±%g" % bound)
                )
            return value

        def _layout(self, value):
            if not isinstance(value, str) or not _LAYOUT.match(value):
                raise ApiError(400, "layout must be 1-64 characters of letters, digits and . _ : -")
            return value

        def _presenceOff(self):
            """True when ARCADE_SOCIAL_HALL_PRESENCE=off. Every presence call
            then also empties the in-memory table, so nothing lingers."""
            if config.hallPresence == "on":
                return False
            social.presence.clear()
            return True

        def _refuseWhenOff(self):
            if self._presenceOff():
                raise ApiError(
                    503, "presence in the arcade hall is switched off", headers=(("Retry-After", "300"),), disabled=True
                )

        def apiPresenceList(self, caller):
            self._presenceCaller(caller)
            if self._presenceOff():
                self._layout(self._param("layout"))
                self._json(200, {"people": [], "ttl": social.presence.ttl, "disabled": True})
                return
            layout = self._layout(self._param("layout"))
            live = social.presence.snapshot(layout)
            visible = social.store.presenceVisible(playerId for playerId, _ in live)
            people = []
            for playerId, person in live:
                if playerId not in visible:
                    # deleted, opted out, renamed away or excluded since it was sent
                    social.presence.remove(playerId)
                elif len(people) < presenceModule.MAX_PEOPLE:
                    people.append(person)
            self._json(200, {"people": people, "ttl": social.presence.ttl})

        def apiPresencePost(self, caller):
            self._presenceCaller(caller)
            self._refuseWhenOff()
            body = self._jsonBody(("x", "z", "yaw", "cabinet", "layout"))
            bound = presenceModule.MAX_COORDINATE
            x = self._coordinate(body, "x", bound)
            z = self._coordinate(body, "z", bound)
            yaw = self._coordinate(body, "yaw", 1000.0)
            layout = self._layout(body.get("layout"))
            cabinet = body.get("cabinet")
            if cabinet is not None and (
                not isinstance(cabinet, str)
                or not _SLUG.match(cabinet)
                or social.registry.get(cabinet) is None
            ):
                raise ApiError(400, "cabinet must be null or a game in the registry")
            username, player = self._requirePlayer(create=False)
            if player is None or not player["hall_presence"]:
                raise ApiError(403, "turn on \"Show me in the hall\" first", presence="not-opted-in")
            if player["display_name"] is None:
                raise ApiError(409, "choose a display name first", welcome=config.publicUrl + "/welcome")
            if social.store.isExcluded(username):
                social.presence.remove(player["id"])
                raise ApiError(403, "this account cannot appear in the hall", presence="excluded")
            self._limit(ratelimit.PRESENCE_POSTS_PER_PLAYER, player["id"])
            try:
                presenceId = social.presence.update(
                    player["id"], player["display_name"], x, z, yaw, cabinet, layout
                )
            except presenceModule.Full:
                raise ApiError(503, "the hall is full; try again shortly", headers=(("Retry-After", "10"),))
            self._json(200, {"ok": True, "ttl": social.presence.ttl, "id": presenceId})

        def apiPresenceLeave(self, caller):
            self._presenceCaller(caller)
            self._jsonBody(())
            # Leaving always works, switched off or not.
            self._presenceOff()
            username, player = self._requirePlayer(create=False)
            if player is not None:
                social.presence.remove(player["id"])
            self._json(200, {"ok": True})

        def apiPresenceMe(self, caller):
            self._presenceCaller(caller)
            username, player = self._requirePlayer(create=False)
            answer = {"optedIn": bool(player is not None and player["hall_presence"])}
            if self._presenceOff():
                answer["disabled"] = True
            self._json(200, answer)

        def _optIn(self, username, player):
            """None, or why this account may not appear in the hall."""
            if social.store.isExcluded(username):
                return "This account cannot appear in the hall."
            if player["display_name"] is None:
                return "Choose a display name first."
            social.store.setHallPresence(player["id"], True)
            return None

        def apiPresenceOptIn(self, caller):
            self._presenceCaller(caller)
            self._refuseWhenOff()
            self._jsonBody(())
            username, player = self._requirePlayer()
            self._limit(ratelimit.API_WRITES_PER_PLAYER, player["id"])
            if social.store.isExcluded(username):
                raise ApiError(403, "this account cannot appear in the hall", presence="excluded")
            if player["display_name"] is None:
                raise ApiError(409, "choose a display name first", welcome=config.publicUrl + "/welcome")
            self._optIn(username, player)
            self._json(200, {"optedIn": True})

        def apiPresenceOptOut(self, caller):
            # Opting out always works, switched off or not: the flag is the
            # player's choice and outlives the switch.
            self._presenceCaller(caller)
            self._jsonBody(())
            self._presenceOff()
            username, player = self._requirePlayer(create=False)
            if player is not None:
                social.store.setHallPresence(player["id"], False)
                social.presence.remove(player["id"])
            self._json(200, {"optedIn": False})

        # cloud saves (RFC 0016)

        def _savesError(self, error):
            extra = dict(error.extra)
            if extra.get("head") is not None:
                extra["head"] = self._versionPayload(extra["head"])
            elif "head" in extra:
                extra["head"] = None
            return ApiError(error.status, error.message, saves=error.code, **extra)

        def _versionPayload(self, version):
            version = dict(version)
            version["createdAt"] = _iso(version["createdAt"])
            return version

        def _savesCall(self, function, *arguments):
            try:
                return function(*arguments)
            except savesModule.SavesError as e:
                raise self._savesError(e)

        def _savesGame(self, caller, store):
            """(slug, game) for a saves request, after the kill switch: the
            slug is the caller's Origin, never anything the page sends."""
            slug = self._gameCaller(caller, "cloud saves")
            if not _STORE.match(store):
                raise ApiError(404, "no such store", saves="unknown-store")
            self._savesCall(social.saves.requireOn)
            return slug, self._savesCall(social.saves.game, slug, store)

        def apiSavesStatus(self, caller, store):
            slug, game = self._savesGame(caller, store)
            username, player = self._requirePlayer(create=False)
            payload = self._savesCall(
                social.saves.status, player["id"] if player else None, username, slug, store
            )
            if payload.get("head") is not None:
                payload["head"] = self._versionPayload(payload["head"])
            payload["slug"] = slug
            payload["store"] = store
            self._json(200, payload)

        def apiSavesEnroll(self, caller, store):
            slug, game = self._savesGame(caller, store)
            self._jsonBody(())
            username, player = self._requirePlayer()
            self._limit(ratelimit.API_WRITES_PER_PLAYER, player["id"])
            newly = self._savesCall(social.saves.enroll, player["id"], username, slug, store)
            if newly:
                log("a player turned on cloud saves for %s" % slug)
            self._json(200, {"slug": slug, "store": store, "enrolled": True, "newlyEnrolled": newly})

        def apiSavesUnenroll(self, caller, store):
            slug, game = self._savesGame(caller, store)
            self._jsonBody(())
            username, player = self._requirePlayer(create=False)
            if player is not None:
                social.savesStore.unenroll(player["id"], slug, store)
            self._json(200, {"slug": slug, "store": store, "enrolled": False})

        def apiSavesUpload(self, caller, store):
            slug, game = self._savesGame(caller, store)
            refusal = social.saves.policy.writable(game)
            if refusal is not None:
                raise self._savesError(refusal)
            username, player = self._requirePlayer(create=False)
            if player is None or not social.savesStore.enrolled(player["id"], slug, store):
                if not social.saves.policy.allowed(username):
                    raise ApiError(403, "cloud saves are not open to this account yet", saves="not-allowed")
                raise ApiError(403, "turn on cloud backup for this game first", saves="not-enrolled")
            self._limit(ratelimit.API_WRITES_PER_PLAYER, player["id"])
            wait = social.limiter.hit(ratelimit.SAVES_UPLOADS_PER_GAME, (player["id"], slug))
            if wait:
                raise ApiError(
                    429, "too many uploads; try again later", saves="rate", headers=(("Retry-After", str(wait)),)
                )
            if self._contentLength() > game.maxUploadBytes + UPLOAD_OVERHEAD_BYTES:
                self.close_connection = True
                raise ApiError(
                    413,
                    "these saves are larger than this game's cloud limit",
                    saves="too-large",
                    maxUploadBytes=game.maxUploadBytes,
                )
            raw = self._readBody(game.maxUploadBytes + UPLOAD_OVERHEAD_BYTES)
            try:
                body = json.loads(raw.decode("utf-8"), parse_constant=_rejectConstant)
            except (ValueError, UnicodeError):
                raise ApiError(400, "the body is not valid JSON", saves="invalid")
            origin = caller.origin
            result = self._savesCall(social.saves.upload, player["id"], username, slug, store, origin, body)
            self._json(201 if result.created else 200, {"id": result.id, "created": result.created})

        def apiSavesVersions(self, caller, store):
            slug, game = self._savesGame(caller, store)
            username, player = self._requirePlayer(create=False)
            versions = social.savesStore.versions(player["id"], slug, store) if player else []
            self._json(
                200, {"slug": slug, "store": store, "versions": [self._versionPayload(v) for v in versions]}
            )

        def apiSavesVersion(self, caller, store, version):
            slug, game = self._savesGame(caller, store)
            username, player = self._requirePlayer(create=False)
            if player is None:
                raise ApiError(404, "no such version", saves="no-version")
            description, saveFile = self._savesCall(
                social.saves.versionFile, player["id"], slug, store, int(version), _iso
            )
            headers = ()
            if self._param("download") == "1":
                name = "%s-cloud-%s-v%d.json" % (slug, description["createdAtIso"][:10], description["id"])
                headers = (("Content-Disposition", 'attachment; filename="%s"' % name),)
            self._json(200, saveFile, headers=headers)

        def apiSavesPin(self, caller, store, version):
            slug, game = self._savesGame(caller, store)
            refusal = social.saves.policy.writable(game)
            if refusal is not None:
                raise self._savesError(refusal)
            self._jsonBody(())
            username, player = self._requirePlayer(create=False)
            if player is None or not social.savesStore.pin(player["id"], slug, store, int(version)):
                raise ApiError(404, "no such version", saves="no-version")
            self._json(200, {"id": int(version), "pinned": True})

        def apiSavesDeleteGame(self, caller, store):
            slug, game = self._savesGame(caller, store)
            body = self._jsonBody(("confirm",))
            if body.get("confirm") != "delete":
                raise ApiError(400, 'send {"confirm": "delete"} to delete this game\'s cloud saves', saves="invalid")
            username, player = self._requirePlayer(create=False)
            removed = social.savesStore.deleteGame(player["id"], slug, store) if player else 0
            log("a player deleted their cloud saves for %s" % slug)
            self._json(200, {"slug": slug, "store": store, "deleted": removed})

        # operator tools

        def _entryPayload(self, entry):
            entry = dict(entry)
            entry["achievedAt"] = _iso(entry.pop("achieved_at"))
            entry["displayName"] = entry.pop("display_name")
            return entry

        def adminEntry(self, caller, entry):
            found = social.store.entry(int(entry))
            if found is None:
                raise ApiError(404, "no such entry")
            self._json(200, self._entryPayload(found))

        def adminDeleteEntry(self, caller, entry):
            self._jsonBody(())
            if not social.store.deleteEntry(int(entry)):
                raise ApiError(404, "no such entry")
            log("operator removed leaderboard entry %s" % entry)
            self._json(200, {"deleted": int(entry)})

        def adminLog(self, caller, slug, board):
            limit = self._intParam("limit", 100, 1, 1000)
            rows = social.store.submissionLog(slug, board, limit)
            for row in rows:
                row["receivedAt"] = _iso(row.pop("received_at"))
                row["displayName"] = row.pop("display_name")
                row["accepted"] = bool(row["accepted"])
            self._json(200, {"slug": slug, "board": board, "submissions": rows})

        def adminExclusions(self, caller):
            rows = social.store.exclusions()
            for row in rows:
                row["createdAt"] = _iso(row.pop("created_at"))
            self._json(200, {"exclusions": rows})

        def _username(self, username):
            username = username.strip().lower()
            if not _USERNAME.match(username):
                raise ApiError(400, "not a username")
            return username

        def adminExclude(self, caller, username):
            username = self._username(username)
            body = self._jsonBody(("reason",))
            reason = body.get("reason")
            if reason is not None and (not isinstance(reason, str) or len(reason) > 200):
                raise ApiError(400, "reason must be a string of at most 200 characters")
            social.store.exclude(username, reason)
            social.forgetPresence(username)
            log("operator excluded an account from leaderboards")
            self._json(200, {"excluded": username})

        def adminUnexclude(self, caller, username):
            username = self._username(username)
            self._jsonBody(())
            if not social.store.unexclude(username):
                raise ApiError(404, "that account is not excluded")
            self._json(200, {"unexcluded": username})

        def adminDeleteLikes(self, caller, username):
            username = self._username(username)
            self._jsonBody(())
            removed = social.store.deleteLikesOf(username)
            log("operator removed %d like(s) from one account" % removed)
            self._json(200, {"deleted": removed})

        # --- pages ------------------------------------------------------------------

        def _csrf(self):
            """The form CSRF token: the existing cookie, or a new one set now."""
            if self._csrfToken is None:
                token = self._cookie(CSRF_COOKIE)
                if not token or len(token) < 32:
                    token = secrets.token_urlsafe(32)
                    self._setCookie(CSRF_COOKIE, token, None, sameSite="Strict")
                self._csrfToken = token
            return self._csrfToken

        def _form(self):
            """A POSTed form, after the CSRF checks: the Origin must be this
            service's own and the form's token must match the cookie."""
            if self.headers.get("Origin") != config.serviceOrigin:
                self._drain()
                raise _PageError(403, "This form must be sent from %s." % config.serviceOrigin)
            contentType = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if contentType != "application/x-www-form-urlencoded":
                self._drain()
                raise _PageError(415, "Unsupported form encoding.")
            try:
                raw = self._readBody(MAX_FORM_BYTES).decode("utf-8")
            except UnicodeError:
                raise _PageError(400, "The form could not be read.")
            fields = dict((key, values[0]) for key, values in parse_qs(raw, keep_blank_values=True).items())
            cookie = self._cookie(CSRF_COOKIE)
            token = fields.get("csrf", "")
            if not cookie or not token or not hmac.compare_digest(cookie.encode("utf-8"), token.encode("utf-8")):
                raise _PageError(403, "This form has expired. Go back, reload the page and try again.")
            return fields

        def _pages(self, path):
            try:
                self._page(path)
            except _PageError as e:
                self._html(e.status, pages.message("Something went wrong", e.message, "/account", "Your account"))
            except ApiError as e:
                if e.status == 429:
                    self._html(e.status, pages.message("Please wait", "Too many attempts. Try again later."), e.headers)
                else:
                    self._html(e.status, pages.message("Something went wrong", e.message), e.headers)

        def _page(self, path):
            method = "GET" if self.command == "HEAD" else self.command
            route = {
                ("GET", "/"): self.pageRoot,
                ("GET", "/signin"): self.pageSignIn,
                ("POST", "/signin"): self.postSignIn,
                ("GET", "/register"): self.pageRegister,
                ("POST", "/register"): self.postRegister,
                ("GET", "/welcome"): self.pageWelcome,
                ("POST", "/welcome"): self.postWelcome,
                ("GET", "/account"): self.pageAccount,
                ("GET", "/account/name"): self.pageChangeName,
                ("POST", "/account/name"): self.postChangeName,
                ("GET", "/account/export"): self.pageExport,
                ("GET", "/account/saves"): self.pageSaves,
                ("GET", "/account/saves/download"): self.pageSavesDownload,
                ("POST", "/account/saves/delete"): self.postSavesDelete,
                ("POST", "/account/delete"): self.postDelete,
                ("POST", "/account/presence"): self.postPresence,
                ("POST", "/signout"): self.postSignOut,
                ("GET", "/numbers"): self.pageNumbers,
            }.get((method, path))
            if route is None:
                self._noPage()
                return
            route()

        def _noPage(self):
            self._drain()
            self._html(404, pages.message("Not found", "There is nothing here.", "/account", "Your account"))

        def pageNumbers(self):
            """How the games are played, for an operator. Anyone else signed in
            is told what an unknown address is told."""
            username = self._signedIn() if config.numbersUrl else None
            if config.numbersUrl and username is None:
                self._redirect(self._withReturn("/signin", config.publicUrl + "/numbers"))
                return
            if not social.isOperator(username):
                self._noPage()
                return
            half = activity.document(social.store, datetime.datetime.now(datetime.timezone.utc), numbers.DAYS)
            try:
                page = numbers.fetch(config.numbersUrl, half)
            except numbers.NumbersUnavailable as e:
                log("the numbers page is unavailable: %s" % e)
                self._html(502, pages.message("No numbers", "The arcade gave no answer. Try again in a minute."))
                return
            self._html(200, page)

        def _return(self, fields=None):
            raw = fields.get("return") if fields is not None else self._param("return")
            return social.safeReturn(raw)

        def _withReturn(self, path, returnUrl):
            return "%s?%s" % (path, urlencode({"return": returnUrl}))

        def pageRoot(self):
            self._redirect("/account", 302)

        def pageSignIn(self, error=None, notice=None, username="", status=200):
            returnUrl = self._return()
            self._html(
                status,
                pages.signIn(self._csrf(), returnUrl, self._withReturn("/register", returnUrl), error, notice, username),
            )

        def _afterSignIn(self, tokens, returnUrl):
            self._setAuthCookies(tokens)
            player = social.store.ensurePlayer(tokens.username)
            if player["display_name"] is None:
                self._redirect(self._withReturn("/welcome", returnUrl))
            else:
                self._redirect(returnUrl)

        def postSignIn(self):
            fields = self._form()
            returnUrl = self._return(fields)
            username = fields.get("username", "").strip()
            password = fields.get("password", "")
            csrf = self._csrf()
            registerUrl = self._withReturn("/register", returnUrl)
            if not username or not password or len(username) > 50 or len(password) > 1024:
                self._html(400, pages.signIn(csrf, returnUrl, registerUrl, "Enter your username and password.", None, username[:50]))
                return
            for limit, key in (
                (ratelimit.SIGNIN_PER_IP, self._clientIp()),
                (ratelimit.SIGNIN_PER_USERNAME, username.lower()),
            ):
                wait = social.limiter.hit(limit, key)
                if wait:
                    self._html(
                        429,
                        pages.signIn(csrf, returnUrl, registerUrl, "Too many attempts. Try again in a few minutes.", None, username),
                        (("Retry-After", str(wait)),),
                    )
                    return
            try:
                tokens = social.userauth.login(username, password, clientIp=self._clientIp())
            except (Rejected, Invalid):
                self._html(401, pages.signIn(csrf, returnUrl, registerUrl, "Wrong username or password.", None, username))
                return
            except Busy as e:
                self._html(
                    429,
                    pages.signIn(csrf, returnUrl, registerUrl, "Sign-in is busy. Try again in a minute.", None, username),
                    (("Retry-After", str(e.retryAfter or 60)),),
                )
                return
            self._afterSignIn(tokens, returnUrl)

        def pageRegister(self, error=None, username="", status=200):
            returnUrl = self._return()
            self._html(status, pages.register(self._csrf(), returnUrl, self._withReturn("/signin", returnUrl), error, username))

        def postRegister(self):
            fields = self._form()
            returnUrl = self._return(fields)
            username = fields.get("username", "").strip()
            password = fields.get("password", "")
            csrf = self._csrf()
            signInUrl = self._withReturn("/signin", returnUrl)

            def again(status, error, headers=()):
                self._html(status, pages.register(csrf, returnUrl, signInUrl, error, username[:50]), headers)

            if password != fields.get("password2", ""):
                again(400, "The two passwords do not match.")
                return
            if not 3 <= len(username) <= 50 or not 8 <= len(password) <= 72:
                again(400, "A username is 3 to 50 characters; a password 8 to 72.")
                return
            wait = social.limiter.hit(ratelimit.REGISTER_PER_IP, self._clientIp())
            if wait:
                again(429, "Too many new accounts from here. Try again later.", (("Retry-After", str(wait)),))
                return
            try:
                social.userauth.register(username, password, clientIp=self._clientIp())
            except Conflict:
                again(409, "That username is taken.")
                return
            except Invalid as e:
                again(400, _readableRefusal(e.message))
                return
            except Busy as e:
                again(429, "Sign-up is busy. Try again in a minute.", (("Retry-After", str(e.retryAfter or 60)),))
                return
            try:
                tokens = social.userauth.login(username, password, clientIp=self._clientIp())
            except (Rejected, Invalid, Busy):
                self._redirect(self._withReturn("/signin", returnUrl))
                return
            self._afterSignIn(tokens, returnUrl)

        def _pageSession(self):
            """(username, player) for a page that needs a signed-in player, or
            None after redirecting to the sign-in page."""
            username = self._signedIn()
            if username is None:
                self._drain()
                self._redirect(self._withReturn("/signin", config.publicUrl + self.path.split("?")[0]), 303)
                return None
            return username, social.store.ensurePlayer(username)

        def pageWelcome(self):
            session = self._pageSession()
            if session is None:
                return
            username, player = session
            returnUrl = self._return()
            if player["display_name"] is not None:
                self._redirect(returnUrl)
                return
            self._html(200, pages.chooseName(self._csrf(), returnUrl))

        def _saveName(self, username, fields, returnUrl, current):
            name = fields.get("name", "")
            try:
                checked = displaynames.check(name, operator=social.isOperator(username))
                social.store.setDisplayName(
                    username, checked, displaynames.nameKey(checked), config.nameChangeDays, config.nameHoldDays
                )
            except displaynames.InvalidName as e:
                return str(e), name
            except (NameTaken, NameHeld):
                return "That display name is taken; please choose another.", name
            except NameTooSoon as e:
                return "You can next change your display name on %s." % _day(e.nextChangeAt), name
            return None, name

        def postWelcome(self):
            fields = self._form()
            session = self._pageSession()
            if session is None:
                return
            username, player = session
            returnUrl = self._return(fields)
            if player["display_name"] is not None:
                self._redirect(returnUrl)
                return
            error, name = self._saveName(username, fields, returnUrl, None)
            if error:
                self._html(400, pages.chooseName(self._csrf(), returnUrl, error, name))
                return
            self._redirect(returnUrl)

        def _nextChange(self, player):
            if player["display_name"] is None or player["name_changed_at"] is None:
                return None
            nextChange = player["name_changed_at"] + config.nameChangeDays * 86400000
            return _day(nextChange) if social.store.clock() < nextChange else None

        def pageAccount(self, error=None, notice=None, status=200):
            session = self._pageSession()
            if session is None:
                return
            username, player = session
            if player["display_name"] is None and error is None and notice is None:
                self._redirect(self._withReturn("/welcome", config.publicUrl + "/account"))
                return
            self._html(
                status,
                pages.account(
                    self._csrf(),
                    username,
                    player["display_name"],
                    social.store.summary(username),
                    self._return(),
                    error,
                    notice,
                    self._nextChange(player),
                    bool(player["hall_presence"]),
                    config.hallPresence == "off",
                ),
            )

        def postPresence(self):
            fields = self._form()
            session = self._pageSession()
            if session is None:
                return
            username, player = session
            self._limit(ratelimit.ACCOUNT_FORMS_PER_PLAYER, player["id"])
            if fields.get("show") == "on" and self._presenceOff():
                self.pageAccount(error="Presence in the arcade hall is switched off for now.", status=503)
                return
            if fields.get("show") == "on":
                error = self._optIn(username, player)
                if error:
                    self.pageAccount(error=error, status=403 if "cannot" in error else 400)
                    return
                notice = "You now appear in the arcade hall, by display name, while you have it open."
            else:
                social.store.setHallPresence(player["id"], False)
                social.presence.remove(player["id"])
                notice = "You no longer appear in the arcade hall."
            self.pageAccount(notice=notice)

        def pageChangeName(self):
            session = self._pageSession()
            if session is None:
                return
            username, player = session
            if player["display_name"] is None:
                self._redirect(self._withReturn("/welcome", config.publicUrl + "/account"))
                return
            self._html(
                200,
                pages.chooseName(
                    self._csrf(), config.publicUrl + "/account", None, "", player["display_name"], self._nextChange(player)
                ),
            )

        def postChangeName(self):
            fields = self._form()
            session = self._pageSession()
            if session is None:
                return
            username, player = session
            self._limit(ratelimit.ACCOUNT_FORMS_PER_PLAYER, player["id"])
            error, name = self._saveName(username, fields, None, player["display_name"])
            if error:
                self._html(
                    400,
                    pages.chooseName(
                        self._csrf(), config.publicUrl + "/account", error, name, player["display_name"], self._nextChange(player)
                    ),
                )
                return
            self._redirect("/account")

        def pageExport(self):
            session = self._pageSession()
            if session is None:
                return
            username, _ = session
            exported = social.store.export(username) or {}
            player = social.store.player(username)
            if player is not None:
                # What is held, not the saves themselves: each version is a
                # download of its own on /account/saves (RFC 0016 §5). Every
                # version is listed; they are read a page at a time as the
                # export is written, so a long history is never all in memory.
                cloud = []
                for game in social.savesStore.games(player["id"]):
                    game["versions"] = (
                        self._versionPayload(v)
                        for v in social.savesStore.allVersions(player["id"], game["slug"], game["store"])
                    )
                    cloud.append(game)
                exported["cloudSaves"] = cloud
            # Written in full before the headers, so a failure part way is a
            # 500 rather than a truncated download.
            with tempfile.SpooledTemporaryFile(max_size=EXPORT_SPOOL_BYTES) as out:
                _writeJson(out, exported)
                out.write(b"\n")
                length = out.tell()
                out.seek(0)
                self._sendFile(
                    200,
                    out,
                    length,
                    "application/json",
                    (
                        ("Content-Disposition", 'attachment; filename="arcade-social-data.json"'),
                        ("Cache-Control", "no-store"),
                    ),
                )

        def pageSaves(self, error=None, notice=None, status=200):
            session = self._pageSession()
            if session is None:
                return
            username, player = session
            games = []
            available = social.saves.policy.mode != savesModule.OFF
            if available:
                for game in social.savesStore.games(player["id"]):
                    registered = social.registry.get(game["slug"])
                    versions = social.savesStore.versions(player["id"], game["slug"], game["store"], limit=20)
                    for version in versions:
                        version["createdAt"] = _iso(version["createdAt"])
                    game["title"] = getattr(registered, "title", None) or game["slug"]
                    game["count"] = game["versions"]
                    game["versions"] = versions
                    games.append(game)
            self._html(status, pages.saves(self._csrf(), games, available, error, notice))

        def pageSavesDownload(self):
            session = self._pageSession()
            if session is None:
                return
            username, player = session
            slug = self._param("slug") or ""
            store = self._param("store") or ""
            versionId = self._param("id") or ""
            if not _SLUG.match(slug) or not _STORE.match(store) or not versionId.isdigit() or len(versionId) > 18:
                raise _PageError(404, "No such saved version.")
            if social.saves.policy.mode == savesModule.OFF:
                raise _PageError(503, "Cloud saves are unavailable right now.")
            try:
                description, saveFile = social.saves.versionFile(player["id"], slug, store, int(versionId), _iso)
            except savesModule.SavesError:
                raise _PageError(404, "No such saved version.")
            body = (json.dumps(saveFile, indent=1, sort_keys=True) + "\n").encode("utf-8")
            name = "%s-cloud-%s-v%d.json" % (slug, description["createdAtIso"][:10], description["id"])
            self._send(
                200,
                body,
                "application/json",
                (("Content-Disposition", 'attachment; filename="%s"' % name), ("Cache-Control", "no-store")),
            )

        def postSavesDelete(self):
            fields = self._form()
            session = self._pageSession()
            if session is None:
                return
            username, player = session
            slug = fields.get("slug", "")
            store = fields.get("store", "")
            if not _SLUG.match(slug) or not _STORE.match(store):
                self.pageSaves(error="No such game.", status=400)
                return
            if social.saves.policy.mode == savesModule.OFF:
                self.pageSaves(status=503)
                return
            if fields.get("confirm", "").strip().lower() != "delete":
                self.pageSaves(error="Type delete to confirm. Nothing was deleted.", status=400)
                return
            removed = social.savesStore.deleteGame(player["id"], slug, store)
            log("a player deleted their cloud saves for %s" % slug)
            title = getattr(social.registry.get(slug), "title", None) or slug
            self.pageSaves(notice="Deleted %d cloud version(s) of %s. Your browsers' saves are untouched." % (removed, title))

        def postDelete(self):
            fields = self._form()
            session = self._pageSession()
            if session is None:
                return
            username, player = session
            if fields.get("confirm", "").strip().lower() != "delete":
                self.pageAccount(error="Type delete to confirm.", status=400)
                return
            social.deletePlayer(username)
            log("a player deleted their data")
            self._signOut()
            self._html(
                200,
                pages.message(
                    "Your data is deleted",
                    "Every score, achievement, like, cloud save, your hall presence and your display name "
                    "are gone from this service, "
                    "and you are signed out. Your UserAuth account itself still exists.",
                    config.defaultReturn,
                    "Back to the games",
                ),
            )

        def postSignOut(self):
            fields = self._form()
            returnUrl = self._return(fields)
            self._signOut()
            self._redirect(returnUrl)

    return Handler


class _PageError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def makeServer(social, host="0.0.0.0", port=8080):
    return Server((host, port), makeHandler(social))


def startMaintenance(social, intervalSeconds=3600):
    """Prune the submission log now and then every interval, on a daemon thread."""

    def loop():
        while True:
            try:
                social.maintain()
            except Exception as e:  # keep the thread alive; the next run retries
                log("maintenance failed: %s" % e)
            time.sleep(intervalSeconds)

    thread = threading.Thread(target=loop, name="maintenance", daemon=True)
    thread.start()
    return thread
