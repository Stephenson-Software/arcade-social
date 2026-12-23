# @author Daniel McCoy Stephenson
"""Configuration, read from ARCADE_SOCIAL_* environment variables, and the three
reviewed files the service reads from the gateway repository:

  games.yaml   arcade's registry (which games exist, their slugs and aliases);
               it decides which origins may call the service (RFC 0013 §2)
  boards.yaml  each game's leaderboards and achievements (RFC 0014 §1)
  saves.yaml   which games keep cloud saves, and their limits (RFC 0016 §2);
               optional: a missing file means no game has cloud saves

All three are reloaded when they change on disk. A file that no longer parses is
logged and the last good copy stays in force, as arcade does with games.yaml.
"""

import os
import sys
import threading
from urllib.parse import urlparse

from arcade_social import boards as boardsModule
from arcade_social import registry as registryModule
from arcade_social import savesconfig as savesConfigModule


def log(message):
    print("[arcade-social] %s" % message, file=sys.stderr, flush=True)


def _flag(value):
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _names(value):
    return tuple(name.strip().lower() for name in (value or "").split(",") if name.strip())


def _accounts(value):
    """ARCADE_SOCIAL_SAVES_ACCOUNTS: "*" is everyone (None); otherwise the
    listed usernames. Unset or empty is nobody, so turning saves on never
    opens them to every account by accident."""
    if (value or "").strip() == "*":
        return None
    return frozenset(_names(value))


def _list(value):
    return tuple(item.strip() for item in (value or "").split(",") if item.strip())


# The walkable arcade hall: https://play.danielstephenson.dev/hall/ (the bare
# game domain) and https://arcade.danielstephenson.dev.
DEFAULT_HALL_ORIGINS = ("https://play.danielstephenson.dev", "https://arcade.danielstephenson.dev")


class ConfigError(ValueError):
    """A configuration value is unusable. The message names the variable."""


class Config(object):
    """Everything the server needs."""

    def __init__(
        self,
        publicUrl="https://api.play.danielstephenson.dev",
        portalOrigin="https://danielstephenson.dev",
        gameDomain="play.danielstephenson.dev",
        registryPath="/config/arcade/games.yaml",
        boardsPath="/config/play/boards.yaml",
        databasePath="/data/arcade-social.sqlite3",
        userauthUrl="http://userauth:9998",
        operators=(),
        trustForwardedFor=False,
        forwardClientIp=False,
        refreshDays=30,
        nameChangeDays=30,
        nameHoldDays=30,
        logRetentionDays=90,
        validateCacheSeconds=60,
        userauthTimeout=5.0,
        defaultReturn="https://danielstephenson.dev/play",
        savesMode="off",
        savesAccounts=frozenset(),
        savesDatabasePath="/data/saves.sqlite3",
        savesConfigPath="/config/play/saves.yaml",
        savesPlayerMaxBytes=300 * 1024 * 1024,
        savesDatabaseMaxBytes=10 * 1024 * 1024 * 1024,
        hallOrigins=DEFAULT_HALL_ORIGINS,
        hallPresence="on",
        numbersUrl="",
    ):
        parsed = urlparse(publicUrl)
        if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.path not in ("", "/"):
            raise ConfigError("ARCADE_SOCIAL_PUBLIC_URL must be scheme://host, got %r" % publicUrl)
        self.publicUrl = publicUrl.rstrip("/")
        # The service's own origin: where its sign-in pages live and where its
        # host-only cookies are set (RFC 0013 §1).
        self.serviceOrigin = "%s://%s" % (parsed.scheme, parsed.netloc.lower())
        portal = urlparse(portalOrigin)
        if portal.scheme != "https" or not portal.hostname or portal.path not in ("", "/"):
            raise ConfigError("ARCADE_SOCIAL_PORTAL_ORIGIN must be https://host, got %r" % portalOrigin)
        self.portalOrigin = "https://%s" % portal.netloc.lower()
        self.gameDomain = gameDomain.lower().strip(".")
        self.registryPath = registryPath
        self.boardsPath = boardsPath
        self.databasePath = databasePath
        self.userauthUrl = userauthUrl.rstrip("/")
        self.operators = frozenset(name.lower() for name in operators)
        self.trustForwardedFor = bool(trustForwardedFor)
        self.forwardClientIp = bool(forwardClientIp)
        self.refreshDays = int(refreshDays)
        self.nameChangeDays = int(nameChangeDays)
        self.nameHoldDays = int(nameHoldDays)
        self.logRetentionDays = int(logRetentionDays)
        self.validateCacheSeconds = min(60, int(validateCacheSeconds))
        self.userauthTimeout = float(userauthTimeout)
        self.defaultReturn = defaultReturn
        savesMode = str(savesMode).strip().lower()
        if savesMode not in ("off", "readonly", "on"):
            raise ConfigError("ARCADE_SOCIAL_SAVES must be off, readonly or on, got %r" % savesMode)
        self.savesMode = savesMode
        self.savesAccounts = savesAccounts if savesAccounts is None else frozenset(n.lower() for n in savesAccounts)
        self.savesDatabasePath = savesDatabasePath
        self.savesConfigPath = savesConfigPath
        self.savesPlayerMaxBytes = int(savesPlayerMaxBytes)
        self.savesDatabaseMaxBytes = int(savesDatabaseMaxBytes)
        self.hallOrigins = self._hallOrigins(hallOrigins)
        hallPresence = str(hallPresence).strip().lower()
        if hallPresence not in ("off", "on"):
            raise ConfigError("ARCADE_SOCIAL_HALL_PRESENCE must be off or on, got %r" % hallPresence)
        # The kill switch for live presence (RFC 0030): off answers every
        # listing with nobody and refuses new poses and opt-ins, without a hall deploy.
        self.hallPresence = hallPresence
        # arcade's internal numbers page, shown to operators at /numbers; empty: no such page.
        if numbersUrl and urlparse(numbersUrl).scheme not in ("http", "https"):
            raise ConfigError("ARCADE_SOCIAL_NUMBERS_URL must be http(s)://host/path, got %r" % numbersUrl)
        self.numbersUrl = numbersUrl

    def _hallOrigins(self, values):
        """The walkable hall's origins: https://host each, never a game's slug
        host, the portal or this service, so no origin is two kinds at once."""
        checked = []
        for value in values:
            parsed = urlparse(value.strip())
            host = (parsed.hostname or "").lower()
            try:
                port = parsed.port
            except ValueError:
                port = "bad"
            if parsed.scheme != "https" or not host or port is not None or parsed.path not in ("", "/") \
                    or parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise ConfigError("ARCADE_SOCIAL_HALL_ORIGINS entries must be https://host, got %r" % value)
            origin = "https://" + host
            if host.endswith("." + self.gameDomain) or origin in (self.portalOrigin, self.serviceOrigin):
                raise ConfigError(
                    "ARCADE_SOCIAL_HALL_ORIGINS entry %r is a game, the portal or this service" % value
                )
            if origin not in checked:
                checked.append(origin)
        return tuple(checked)

    @classmethod
    def fromEnvironment(cls, environ=None):
        environ = os.environ if environ is None else environ

        def get(name, default):
            return environ.get("ARCADE_SOCIAL_" + name, default)

        try:
            return cls(
                publicUrl=get("PUBLIC_URL", "https://api.play.danielstephenson.dev"),
                portalOrigin=get("PORTAL_ORIGIN", "https://danielstephenson.dev"),
                gameDomain=get("GAME_DOMAIN", "play.danielstephenson.dev"),
                registryPath=get("REGISTRY", "/config/arcade/games.yaml"),
                boardsPath=get("BOARDS", "/config/play/boards.yaml"),
                databasePath=get("DB", "/data/arcade-social.sqlite3"),
                userauthUrl=get("USERAUTH_URL", "http://userauth:9998"),
                operators=_names(get("OPERATORS", "")),
                trustForwardedFor=_flag(get("TRUST_FORWARDED_FOR", "false")),
                forwardClientIp=_flag(get("FORWARD_CLIENT_IP", "false")),
                refreshDays=int(get("REFRESH_DAYS", "30")),
                nameChangeDays=int(get("NAME_CHANGE_DAYS", "30")),
                nameHoldDays=int(get("NAME_HOLD_DAYS", "30")),
                logRetentionDays=int(get("LOG_RETENTION_DAYS", "90")),
                validateCacheSeconds=int(get("VALIDATE_CACHE_SECONDS", "60")),
                userauthTimeout=float(get("USERAUTH_TIMEOUT", "5")),
                defaultReturn=get("DEFAULT_RETURN", "https://danielstephenson.dev/play"),
                savesMode=get("SAVES", "off"),
                savesAccounts=_accounts(get("SAVES_ACCOUNTS", "")),
                savesDatabasePath=get("SAVES_DB", "/data/saves.sqlite3"),
                savesConfigPath=get("SAVES_CONFIG", "/config/play/saves.yaml"),
                savesPlayerMaxBytes=int(get("SAVES_PLAYER_MAX_BYTES", str(300 * 1024 * 1024))),
                savesDatabaseMaxBytes=int(get("SAVES_DB_MAX_BYTES", str(10 * 1024 * 1024 * 1024))),
                hallOrigins=_list(get("HALL_ORIGINS", ",".join(DEFAULT_HALL_ORIGINS))),
                hallPresence=get("HALL_PRESENCE", "on"),
                numbersUrl=get("NUMBERS_URL", ""),
            )
        except ValueError as e:
            if isinstance(e, ConfigError):
                raise
            raise ConfigError("a numeric ARCADE_SOCIAL_* variable is not a number: %s" % e)


class FileHolder(object):
    """A parsed file, reloaded when its mtime changes. A file that no longer
    parses is logged and the last good value stays in force."""

    def __init__(self, path, loader, empty, describe, errors):
        self.path = path
        self._loader = loader
        self._describe = describe
        self._errors = errors
        self._lock = threading.Lock()
        self._mtime = None
        self._value = empty
        self.refresh(initial=True)

    optional = False

    def refresh(self, initial=False):
        try:
            mtime = os.stat(self.path).st_mtime_ns
        except OSError as e:
            if self.optional and not os.path.exists(self.path):
                # An optional file that is absent is the empty value (saves.yaml
                # before the gateway adds one); one that was there and went away
                # keeps the last good value, as any unreadable file does.
                if initial:
                    log("%s absent: %s" % (self.path, self._describe(self._value)))
                    return
            if initial:
                raise
            log("%s unreadable, keeping the last good one: %s" % (self.path, e))
            return
        with self._lock:
            if mtime == self._mtime:
                return
            try:
                loaded = self._loader(self.path)
            except self._errors + (OSError,) as e:
                if initial:
                    raise
                log("%s invalid, keeping the last good one: %s" % (self.path, e))
                self._mtime = mtime
                return
            self._value = loaded
            self._mtime = mtime
            log("%s loaded: %s" % (self.path, self._describe(loaded)))

    @property
    def value(self):
        self.refresh()
        return self._value


def registryHolder(config):
    return FileHolder(
        config.registryPath,
        lambda path: registryModule.load(path, domain=config.gameDomain),
        registryModule.Registry([]),
        lambda loaded: "%d game(s)" % len(loaded),
        (registryModule.RegistryError,),
    )


def boardsHolder(config):
    return FileHolder(
        config.boardsPath,
        boardsModule.load,
        boardsModule.Declarations({}),
        lambda loaded: "%d game(s) with boards or achievements" % len(loaded),
        (boardsModule.BoardsError,),
    )


class OptionalFileHolder(FileHolder):
    optional = True


def savesHolder(config):
    return OptionalFileHolder(
        config.savesConfigPath,
        savesConfigModule.load,
        savesConfigModule.SavesConfig({}),
        lambda loaded: "%d game(s) with cloud saves" % len(loaded),
        (savesConfigModule.SavesConfigError,),
    )
