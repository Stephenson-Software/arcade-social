# @author Daniel McCoy Stephenson
"""Stand-ins for arcade_social.ports: plain dictionaries, no SQLite, network or clock."""

from arcade_social.core.hall import Full
from arcade_social.core.identity import Busy, Conflict, Rejected, Tokens


def player(playerId=1, name="Ann A", hall=False, changedAt=None):
    return {"id": playerId, "display_name": name, "hall_presence": hall, "name_changed_at": changedAt}


class FakeStore(object):
    """Answers PlayerStore, ScoreStore, LikeStore and ModerationStore, as the real Store does."""

    def __init__(self, **players):
        self.players = players
        self.calls = []
        self.scores = []
        self.refused = []
        self.likes = set()
        self.excluded = {}
        self.unlocked = {}
        self.full = False

    def player(self, username):
        return self.players.get(username)

    def ensurePlayer(self, username):
        return self.players.setdefault(username, player(len(self.players) + 1, None))

    def summary(self, username):
        return {}

    def export(self, username):
        return {}

    def deleteGameData(self, playerId, slug):
        return 0

    def deletePlayer(self, username):
        self.calls.append("player")
        return self.players.pop(username, None) is not None

    def presenceVisible(self, playerIds):
        shown = set(
            p["id"] for name, p in self.players.items() if p["hall_presence"] and name not in self.excluded
        )
        return shown & set(playerIds)

    def setHallPresence(self, playerId, on):
        for found in self.players.values():
            if found["id"] == playerId:
                found["hall_presence"] = on

    def submitScore(self, playerId, slug, board, value, run=None):
        if self.full:
            return None
        self.scores.append((playerId, slug, board.id, value))
        return {"best": value, "improved": True, "rank": 1}

    def logRefused(self, playerId, slug, board, value, run, reason):
        self.refused.append((playerId, slug, board, value, reason))

    def top(self, slug, board, limit):
        return [], 0

    def champions(self):
        return {}

    def aroundPlayer(self, playerId, slug, board, window):
        return [], None

    def playerBests(self, playerId, slug, declarations):
        return []

    def unlock(self, playerId, slug, achievementId):
        newly = (playerId, slug, achievementId) not in self.unlocked
        return newly, self.unlocked.setdefault((playerId, slug, achievementId), 1000)

    def playerUnlocks(self, playerId, slug):
        return [{"achievement": a} for p, s, a in self.unlocked if (p, s) == (playerId, slug)]

    def achievementShares(self, slug):
        return 3, {"secret": 1}

    def like(self, playerId, slug):
        self.likes.add((playerId, slug))
        return self.likeCounts()[slug]

    def unlike(self, playerId, slug):
        self.likes.discard((playerId, slug))
        return self.likeCounts().get(slug, 0)

    def likeCounts(self):
        counts = {}
        for _, slug in self.likes:
            counts[slug] = counts.get(slug, 0) + 1
        return counts

    def likedBy(self, playerId):
        return sorted(slug for p, slug in self.likes if p == playerId)

    def entry(self, entryId):
        return {"id": 1} if entryId == 1 else None

    def deleteEntry(self, entryId):
        return entryId == 1

    def submissionLog(self, slug, board, limit):
        return []

    def exclude(self, username, reason):
        self.excluded[username] = reason

    def unexclude(self, username):
        return self.excluded.pop(username, self) is not self

    def isExcluded(self, username):
        return username in self.excluded

    def exclusions(self):
        return sorted(self.excluded)

    def deleteLikesOf(self, username):
        return 0


class FakeVault(object):
    def __init__(self, calls=None):
        self.calls = calls if calls is not None else []

    def enrolled(self, playerId, slug, store):
        return False

    def unenroll(self, playerId, slug, store):
        pass

    def games(self, playerId):
        return []

    def versions(self, playerId, slug, store, limit=200):
        return []

    def allVersions(self, playerId, slug, store, pageSize=200):
        return iter(())

    def pin(self, playerId, slug, store, versionId):
        return False

    def deleteGame(self, playerId, slug, store):
        return 0

    def deletePlayer(self, playerId):
        self.calls.append("saves")


class FakeAccounts(object):
    def __init__(self, **passwords):
        self.passwords = passwords
        self.busy = False

    def _tokens(self, username):
        return Tokens("access-" + username, "refresh-" + username, username, 9999999999)

    def validate(self, accessToken):
        return accessToken[len("access-") :] or None

    def refresh(self, refreshToken, clientIp=None):
        return self._tokens(refreshToken[len("refresh-") :])

    def login(self, username, password, clientIp=None):
        if self.busy:
            raise Busy("busy", 429)
        if self.passwords.get(username) != password:
            raise Rejected("no", 401)
        return self._tokens(username)

    def register(self, username, password, clientIp=None):
        if username in self.passwords:
            raise Conflict("taken", 409)
        self.passwords[username] = password

    def logout(self, accessToken):
        pass


class FakeNames(object):
    def __init__(self, problem=None):
        self.problem = problem
        self.saved = []

    def change(self, username, name, key, changeDays, holdDays):
        if self.problem is None:
            self.saved.append((username, name))
        return self.problem


class FakePoses(object):
    def __init__(self, room=9):
        self.room = room
        self.poses = {}

    def update(self, playerId, name, x, z, yaw, cabinet, layout):
        if playerId not in self.poses and len(self.poses) >= self.room:
            raise Full("full")
        self.poses[playerId] = (layout, {"name": name})
        return "id-%d" % playerId

    def remove(self, playerId):
        return self.poses.pop(playerId, None) is not None

    def clear(self):
        self.poses.clear()

    def snapshot(self, layout, limit=None):
        return [(p, person) for p, (where, person) in self.poses.items() if where == layout][:limit]


class FakeLimits(object):
    """Allows everything except the limits named in `spent`."""

    def __init__(self, *spent):
        self.spent = set(limit.name for limit in spent)
        self.hits = []

    def hit(self, limit, key):
        self.hits.append((limit.name, key))
        return 7 if limit.name in self.spent else 0
