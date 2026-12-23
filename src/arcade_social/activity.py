# @author Daniel McCoy Stephenson
"""How much each game was used per UTC day, for the arcade's weekly report.

Counts only: accepted scores, achievements unlocked and likes given, per game
and day. No account, name or score value leaves the database this way, and
accounts hidden from the boards are left out here too. Read from a shell on
the server (`python -m arcade_social export-activity`) and by the operator's
numbers page (numbers.py), never by a public address.

Accepted scores go back as far as the submission log does (90 days by
default). Likes and unlocks go back to the first one, but one taken back, or
one of an account since deleted, is no longer there to count.
"""

import datetime

_HIDDEN = "player_id NOT IN (SELECT p.id FROM player p JOIN exclusion e ON e.username = p.username)"
_COUNTS = (
    ("scores", "score_log", "received_at", "accepted = 1"),
    ("unlocks", "unlock", "unlocked_at", "1"),
    ("likes", "game_like", "created_at", "1"),
)


def perDay(store, sinceMillis, untilMillis):
    """{slug: {"YYYY-MM-DD": {"scores": n, "unlocks": n, "likes": n}}}, with
    only the counts that are not zero, from `sinceMillis` to before
    `untilMillis`."""
    games = {}
    with store.reading() as connection:
        for name, table, stamp, condition in _COUNTS:
            rows = connection.execute(
                "SELECT slug, date(%s / 1000, 'unixepoch'), COUNT(*) FROM %s WHERE %s >= ? AND %s < ? AND %s AND %s GROUP BY 1, 2"
                % (stamp, table, stamp, stamp, condition, _HIDDEN),
                (sinceMillis, untilMillis),
            )
            for slug, day, n in rows:
                games.setdefault(slug, {}).setdefault(day, {})[name] = n
    return games


def document(store, now, days):
    """The export: `days` whole UTC days up to and including `now`'s, which is
    unfinished. A reader may replace exactly the days it covers, so ask for no
    more than the submission log keeps."""
    day = datetime.timedelta(days=1)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    first = today - (days - 1) * day
    return {
        "format": 1,
        "from_day": first.date().isoformat(),
        "to_day": today.date().isoformat(),
        "made_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "games": perDay(store, int(first.timestamp() * 1000), int((today + day).timestamp() * 1000)),
    }
