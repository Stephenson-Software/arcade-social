# @author Daniel McCoy Stephenson
"""Cloud saves (RFC 0016): the game is always the caller's Origin."""

import json

from arcade_social import ratelimit
from arcade_social.config import log
from arcade_social.core.dates import iso
from arcade_social.web.api.lookup import gameCaller
from arcade_social.web.errors import ApiError
from arcade_social.web.exchange import UPLOAD_OVERHEAD_BYTES
from arcade_social.web.patterns import STORE, rejectConstant
from arcade_social.web.session import requirePlayer
from arcade_social import saves as savesModule


def savesError(error):
    extra = dict(error.extra)
    if extra.get("head") is not None:
        extra["head"] = versionPayload(extra["head"])
    elif "head" in extra:
        extra["head"] = None
    return ApiError(error.status, error.message, saves=error.code, **extra)


def versionPayload(version):
    version = dict(version)
    version["createdAt"] = iso(version["createdAt"])
    return version


def savesCall(function, *arguments):
    try:
        return function(*arguments)
    except savesModule.SavesError as e:
        raise savesError(e)


def savesGame(request, caller, store):
    """(slug, game) for a saves request, after the kill switch: the
    slug is the caller's Origin, never anything the page sends."""
    slug = gameCaller(caller, "cloud saves")
    if not STORE.match(store):
        raise ApiError(404, "no such store", saves="unknown-store")
    savesCall(request.social.saves.requireOn)
    return slug, savesCall(request.social.saves.game, slug, store)


def apiSavesStatus(request, caller, store):
    slug, game = savesGame(request, caller, store)
    username, player = requirePlayer(request, create=False)
    payload = savesCall(request.social.saves.status, player["id"] if player else None, username, slug, store)
    if payload.get("head") is not None:
        payload["head"] = versionPayload(payload["head"])
    payload["slug"] = slug
    payload["store"] = store
    request.json(200, payload)


def apiSavesEnroll(request, caller, store):
    slug, game = savesGame(request, caller, store)
    request.jsonBody(())
    username, player = requirePlayer(request)
    request.limit(ratelimit.API_WRITES_PER_PLAYER, player["id"])
    newly = savesCall(request.social.saves.enroll, player["id"], username, slug, store)
    if newly:
        log("a player turned on cloud saves for %s" % slug)
    request.json(200, {"slug": slug, "store": store, "enrolled": True, "newlyEnrolled": newly})


def apiSavesUnenroll(request, caller, store):
    slug, game = savesGame(request, caller, store)
    request.jsonBody(())
    username, player = requirePlayer(request, create=False)
    if player is not None:
        request.social.savesStore.unenroll(player["id"], slug, store)
    request.json(200, {"slug": slug, "store": store, "enrolled": False})


def apiSavesUpload(request, caller, store):
    slug, game = savesGame(request, caller, store)
    refusal = request.social.saves.policy.writable(game)
    if refusal is not None:
        raise savesError(refusal)
    username, player = requirePlayer(request, create=False)
    if player is None or not request.social.savesStore.enrolled(player["id"], slug, store):
        if not request.social.saves.policy.allowed(username):
            raise ApiError(403, "cloud saves are not open to this account yet", saves="not-allowed")
        raise ApiError(403, "turn on cloud backup for this game first", saves="not-enrolled")
    request.limit(ratelimit.API_WRITES_PER_PLAYER, player["id"])
    wait = request.social.limiter.hit(ratelimit.SAVES_UPLOADS_PER_GAME, (player["id"], slug))
    if wait:
        raise ApiError(
            429, "too many uploads; try again later", saves="rate", headers=(("Retry-After", str(wait)),)
        )
    if request.contentLength() > game.maxUploadBytes + UPLOAD_OVERHEAD_BYTES:
        request.close_connection = True
        raise ApiError(
            413,
            "these saves are larger than this game's cloud limit",
            saves="too-large",
            maxUploadBytes=game.maxUploadBytes,
        )
    raw = request.readBody(game.maxUploadBytes + UPLOAD_OVERHEAD_BYTES)
    try:
        body = json.loads(raw.decode("utf-8"), parse_constant=rejectConstant)
    except (ValueError, UnicodeError):
        raise ApiError(400, "the body is not valid JSON", saves="invalid")
    origin = caller.origin
    result = savesCall(request.social.saves.upload, player["id"], username, slug, store, origin, body)
    request.json(201 if result.created else 200, {"id": result.id, "created": result.created})


def apiSavesVersions(request, caller, store):
    slug, game = savesGame(request, caller, store)
    username, player = requirePlayer(request, create=False)
    versions = request.social.savesStore.versions(player["id"], slug, store) if player else []
    request.json(200, {"slug": slug, "store": store, "versions": [versionPayload(v) for v in versions]})


def apiSavesVersion(request, caller, store, version):
    slug, game = savesGame(request, caller, store)
    username, player = requirePlayer(request, create=False)
    if player is None:
        raise ApiError(404, "no such version", saves="no-version")
    description, saveFile = savesCall(
        request.social.saves.versionFile, player["id"], slug, store, int(version), iso
    )
    headers = ()
    if request.param("download") == "1":
        name = "%s-cloud-%s-v%d.json" % (slug, description["createdAtIso"][:10], description["id"])
        headers = (("Content-Disposition", 'attachment; filename="%s"' % name),)
    request.json(200, saveFile, headers=headers)


def apiSavesPin(request, caller, store, version):
    slug, game = savesGame(request, caller, store)
    refusal = request.social.saves.policy.writable(game)
    if refusal is not None:
        raise savesError(refusal)
    request.jsonBody(())
    username, player = requirePlayer(request, create=False)
    if player is None or not request.social.savesStore.pin(player["id"], slug, store, int(version)):
        raise ApiError(404, "no such version", saves="no-version")
    request.json(200, {"id": int(version), "pinned": True})


def apiSavesDeleteGame(request, caller, store):
    slug, game = savesGame(request, caller, store)
    body = request.jsonBody(("confirm",))
    if body.get("confirm") != "delete":
        raise ApiError(400, 'send {"confirm": "delete"} to delete this game\'s cloud saves', saves="invalid")
    username, player = requirePlayer(request, create=False)
    removed = request.social.savesStore.deleteGame(player["id"], slug, store) if player else 0
    log("a player deleted their cloud saves for %s" % slug)
    request.json(200, {"slug": slug, "store": store, "deleted": removed})
