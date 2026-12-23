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

import http.server
import threading
import time
from urllib.parse import urlparse, urlunparse

from arcade_social import config as configModule, origins, ratelimit
from arcade_social import saves as savesModule
from arcade_social.adapters.stored_names import StoredNames
from arcade_social.core.accounts import AccountRules
from arcade_social.core.hall import HallRules
from arcade_social.core.likes import LikeRules
from arcade_social.core.moderation import ModerationRules
from arcade_social.core.scores import ScoreRules
from arcade_social.presence import Presence
from arcade_social.saves_store import SavesStore
from arcade_social.store import Store
from arcade_social.userauth import UserAuthClient
from arcade_social.web.handler import Handler

log = configModule.log


class Social(object):
    """The state one server process shares across requests: the real stores and clients, and the rules given them."""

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
                config.savesMode,
                config.savesAccounts,
                config.savesPlayerMaxBytes,
                config.savesDatabaseMaxBytes,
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
        self.presence = Presence()
        self.scores = ScoreRules(self.store, self.limiter)
        self.likes = LikeRules(self.store, self.limiter)
        self.hall = HallRules(
            self.store, self.store, self.presence, self.limiter, isOn=lambda: config.hallPresence == "on"
        )
        self.moderation = ModerationRules(self.store, self.store, self.presence)
        self.accounts = AccountRules(
            self.userauth,
            self.store,
            StoredNames(self.store),
            self.savesStore,
            self.presence,
            self.limiter,
            config,
            now=lambda: self.store.clock(),
        )

    @property
    def registry(self):
        return self.registryHolder.value

    @property
    def boards(self):
        return self.boardsHolder.value

    def caller(self, origin):
        config = self.config
        return origins.classify(
            origin,
            self.registry,
            config.gameDomain,
            config.portalOrigin,
            config.serviceOrigin,
            config.hallOrigins,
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
        return origins.returnOrigins(
            self.registry, config.gameDomain, config.portalOrigin, config.hallOrigins
        )

    def maintain(self):
        removed = self.store.pruneLog(self.config.logRetentionDays)
        if removed:
            log("pruned %d score submission(s) older than %d days" % (removed, self.config.logRetentionDays))


def makeHandler(social):
    return type("Handler", (Handler,), {"social": social})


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
