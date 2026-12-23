# @author Daniel McCoy Stephenson
"""Operator tools."""

from arcade_social.config import log
from arcade_social.core.dates import iso
from arcade_social.core.moderation import accountName


def adminEntry(request, caller, entry):
    found = dict(request.social.moderation.entry(int(entry)))
    found["achievedAt"] = iso(found.pop("achieved_at"))
    found["displayName"] = found.pop("display_name")
    request.json(200, found)


def adminDeleteEntry(request, caller, entry):
    request.jsonBody(())
    request.social.moderation.deleteEntry(int(entry))
    log("operator removed leaderboard entry %s" % entry)
    request.json(200, {"deleted": int(entry)})


def adminLog(request, caller, slug, board):
    limit = request.intParam("limit", 100, 1, 1000)
    rows = request.social.moderation.submissionLog(slug, board, limit)
    for row in rows:
        row["receivedAt"] = iso(row.pop("received_at"))
        row["displayName"] = row.pop("display_name")
        row["accepted"] = bool(row["accepted"])
    request.json(200, {"slug": slug, "board": board, "submissions": rows})


def adminExclusions(request, caller):
    rows = request.social.moderation.exclusions()
    for row in rows:
        row["createdAt"] = iso(row.pop("created_at"))
    request.json(200, {"exclusions": rows})


def adminExclude(request, caller, username):
    username = accountName(username)
    body = request.jsonBody(("reason",))
    request.social.moderation.exclude(username, body.get("reason"))
    log("operator excluded an account from leaderboards")
    request.json(200, {"excluded": username})


def adminUnexclude(request, caller, username):
    username = accountName(username)
    request.jsonBody(())
    request.social.moderation.unexclude(username)
    request.json(200, {"unexcluded": username})


def adminDeleteLikes(request, caller, username):
    username = accountName(username)
    request.jsonBody(())
    removed = request.social.moderation.deleteLikes(username)
    log("operator removed %d like(s) from one account" % removed)
    request.json(200, {"deleted": removed})
