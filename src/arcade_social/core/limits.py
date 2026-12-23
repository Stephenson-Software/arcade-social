# @author Daniel McCoy Stephenson
"""How often each thing may be done. Counting is the RateLimit port's job."""


class Limit(object):
    __slots__ = ("name", "count", "seconds")

    def __init__(self, name, count, seconds):
        self.name = name
        self.count = count
        self.seconds = seconds


# Per client IP.
SIGNIN_PER_IP = Limit("signin-ip", 10, 60)
REGISTER_PER_IP = Limit("register-ip", 5, 3600)
API_WRITES_PER_IP = Limit("writes-ip", 120, 60)
# Per account (the UserAuth username, normalised).
SIGNIN_PER_USERNAME = Limit("signin-username", 10, 900)
API_WRITES_PER_PLAYER = Limit("writes-player", 60, 60)
ACHIEVEMENTS_PER_PLAYER = Limit("achievements-player", 100, 3600)
ACCOUNT_FORMS_PER_PLAYER = Limit("account-player", 20, 3600)
# Per account and game (RFC 0016 §6): a page uploads at most once per 30 s.
SAVES_UPLOADS_PER_GAME = Limit("saves-uploads", 120, 3600)
# Hall presence (RFC 0030 §4): a pose about once a second. Two per second per
# player; per IP, room for a household of opted-in players. These posts do not
# count toward writes-ip, which a single 1 Hz hall would use up on its own.
PRESENCE_POSTS_PER_PLAYER = Limit("presence-player", 2, 1)
PRESENCE_POSTS_PER_IP = Limit("presence-ip", 600, 60)
