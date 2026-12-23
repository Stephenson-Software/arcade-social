# @author Daniel McCoy Stephenson
"""The cloud saves page: download and delete."""

import json

from arcade_social import pages
from arcade_social.config import log
from arcade_social.core.dates import iso
from arcade_social.web.csrf import csrfToken, readForm
from arcade_social.web.errors import PageError
from arcade_social.web.patterns import SLUG, STORE
from arcade_social.web.session import pageSession
from arcade_social import saves as savesModule


def pageSaves(request, error=None, notice=None, status=200):
    session = pageSession(request)
    if session is None:
        return
    username, player = session
    games = []
    available = request.social.saves.policy.mode != savesModule.OFF
    if available:
        for game in request.social.savesStore.games(player["id"]):
            registered = request.social.registry.get(game["slug"])
            versions = request.social.savesStore.versions(player["id"], game["slug"], game["store"], limit=20)
            for version in versions:
                version["createdAt"] = iso(version["createdAt"])
            game["title"] = getattr(registered, "title", None) or game["slug"]
            game["count"] = game["versions"]
            game["versions"] = versions
            games.append(game)
    request.html(status, pages.saves(csrfToken(request), games, available, error, notice))


def pageSavesDownload(request):
    session = pageSession(request)
    if session is None:
        return
    username, player = session
    slug = request.param("slug") or ""
    store = request.param("store") or ""
    versionId = request.param("id") or ""
    if not SLUG.match(slug) or not STORE.match(store) or not versionId.isdigit() or len(versionId) > 18:
        raise PageError(404, "No such saved version.")
    if request.social.saves.policy.mode == savesModule.OFF:
        raise PageError(503, "Cloud saves are unavailable right now.")
    try:
        description, saveFile = request.social.saves.versionFile(
            player["id"], slug, store, int(versionId), iso
        )
    except savesModule.SavesError:
        raise PageError(404, "No such saved version.")
    body = (json.dumps(saveFile, indent=1, sort_keys=True) + "\n").encode("utf-8")
    name = "%s-cloud-%s-v%d.json" % (slug, description["createdAtIso"][:10], description["id"])
    request.send(
        200,
        body,
        "application/json",
        (("Content-Disposition", 'attachment; filename="%s"' % name), ("Cache-Control", "no-store")),
    )


def postSavesDelete(request):
    fields = readForm(request)
    session = pageSession(request)
    if session is None:
        return
    username, player = session
    slug = fields.get("slug", "")
    store = fields.get("store", "")
    if not SLUG.match(slug) or not STORE.match(store):
        pageSaves(request, error="No such game.", status=400)
        return
    if request.social.saves.policy.mode == savesModule.OFF:
        pageSaves(request, status=503)
        return
    if fields.get("confirm", "").strip().lower() != "delete":
        pageSaves(request, error="Type delete to confirm. Nothing was deleted.", status=400)
        return
    removed = request.social.savesStore.deleteGame(player["id"], slug, store)
    log("a player deleted their cloud saves for %s" % slug)
    title = getattr(request.social.registry.get(slug), "title", None) or slug
    pageSaves(
        request,
        notice="Deleted %d cloud version(s) of %s. Your browsers' saves are untouched." % (removed, title),
    )
