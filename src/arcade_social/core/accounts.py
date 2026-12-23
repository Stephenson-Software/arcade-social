# @author Daniel McCoy Stephenson
"""Signing in, registering, display names, and deleting everything about a player."""

from arcade_social import displaynames
from arcade_social.core import limits as L
from arcade_social.core.dates import day
from arcade_social.core.identity import Busy, Conflict, Invalid, Rejected
from arcade_social.core.names import TAKEN as NAME_TAKEN, TOO_SOON
from arcade_social.core.refused import INVALID, TAKEN, TOO_OFTEN, WRONG_LOGIN, Refused

DAY_MILLIS = 86400000


def readableRefusal(message):
    """UserAuth's validation message ("field: message; ...") as sentences,
    without a field name the message already starts with."""
    parts = []
    for part in message.split("; "):
        field, separator, rest = part.partition(": ")
        if separator and rest.lower().startswith(field.lower()):
            part = rest
        parts.append(part[:1].upper() + part[1:])
    return "; ".join(parts)


class AccountRules(object):
    def __init__(self, accounts, players, names, vault, poses, limits, config, now):
        self.accounts = accounts
        self.players = players
        self.names = names
        self.vault = vault
        self.poses = poses
        self.limits = limits
        self.config = config
        self.now = now

    def isOperator(self, username):
        return username is not None and username in self.config.operators

    def signIn(self, username, password, clientIp):
        """The new tokens."""
        if not username or not password or len(username) > 50 or len(password) > 1024:
            raise Refused(INVALID, "Enter your username and password.")
        for limit, key in ((L.SIGNIN_PER_IP, clientIp), (L.SIGNIN_PER_USERNAME, username.lower())):
            wait = self.limits.hit(limit, key)
            if wait:
                raise Refused(TOO_OFTEN, "Too many attempts. Try again in a few minutes.", retryAfter=wait)
        try:
            return self.accounts.login(username, password, clientIp=clientIp)
        except (Rejected, Invalid):
            raise Refused(WRONG_LOGIN, "Wrong username or password.")
        except Busy as e:
            raise Refused(TOO_OFTEN, "Sign-in is busy. Try again in a minute.", retryAfter=e.retryAfter or 60)

    def register(self, username, password, again, clientIp):
        """The new account's tokens, or None if it was made but could not be signed in to yet."""
        if password != again:
            raise Refused(INVALID, "The two passwords do not match.")
        if not 3 <= len(username) <= 50 or not 8 <= len(password) <= 72:
            raise Refused(INVALID, "A username is 3 to 50 characters; a password 8 to 72.")
        wait = self.limits.hit(L.REGISTER_PER_IP, clientIp)
        if wait:
            raise Refused(TOO_OFTEN, "Too many new accounts from here. Try again later.", retryAfter=wait)
        try:
            self.accounts.register(username, password, clientIp=clientIp)
        except Conflict:
            raise Refused(TAKEN, "That username is taken.")
        except Invalid as e:
            raise Refused(INVALID, readableRefusal(e.message))
        except Busy as e:
            raise Refused(TOO_OFTEN, "Sign-up is busy. Try again in a minute.", retryAfter=e.retryAfter or 60)
        try:
            return self.accounts.login(username, password, clientIp=clientIp)
        except (Rejected, Invalid, Busy):
            return None

    def rename(self, username, name):
        """Give the player this display name, or raise Refused with why not."""
        try:
            checked = displaynames.check(name, operator=self.isOperator(username))
        except displaynames.InvalidName as e:
            raise Refused(INVALID, str(e))
        problem = self.names.change(
            username,
            checked,
            displaynames.nameKey(checked),
            self.config.nameChangeDays,
            self.config.nameHoldDays,
        )
        if problem is None:
            return
        if problem.kind == NAME_TAKEN:
            raise Refused(INVALID, "That display name is taken; please choose another.")
        assert problem.kind == TOO_SOON
        raise Refused(INVALID, "You can next change your display name on %s." % day(problem.nextChangeAt))

    def nextRename(self, player):
        """The day the display name may next change, or None if it may now."""
        if player["display_name"] is None or player["name_changed_at"] is None:
            return None
        nextChange = player["name_changed_at"] + self.config.nameChangeDays * DAY_MILLIS
        return day(nextChange) if self.now() < nextChange else None

    def deletePlayer(self, username):
        """Everything held about an account, in both files. The saves file
        goes first, in its own transaction, so a failure between the two
        leaves the player row - and so the saves - still deletable (RFC 0016
        §8), never orphaned saves without a player to find them by."""
        player = self.players.player(username)
        if player is not None:
            self.poses.remove(player["id"])
            self.vault.deletePlayer(player["id"])
        return self.players.deletePlayer(username)
