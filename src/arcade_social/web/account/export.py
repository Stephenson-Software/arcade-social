# @author Daniel McCoy Stephenson
"""Everything held about a player, as one download."""

import tempfile

from arcade_social.web.api.saves import versionPayload
from arcade_social.web.jsonout import EXPORT_SPOOL_BYTES, writeJson
from arcade_social.web.session import pageSession


def pageExport(request):
    session = pageSession(request)
    if session is None:
        return
    username, _ = session
    exported = request.social.store.export(username) or {}
    player = request.social.store.player(username)
    if player is not None:
        # What is held, not the saves themselves: each version is a
        # download of its own on /account/saves (RFC 0016 §5). Every
        # version is listed; they are read a page at a time as the
        # export is written, so a long history is never all in memory.
        cloud = []
        for game in request.social.savesStore.games(player["id"]):
            game["versions"] = (
                versionPayload(v)
                for v in request.social.savesStore.allVersions(player["id"], game["slug"], game["store"])
            )
            cloud.append(game)
        exported["cloudSaves"] = cloud
    # Written in full before the headers, so a failure part way is a
    # 500 rather than a truncated download.
    with tempfile.SpooledTemporaryFile(max_size=EXPORT_SPOOL_BYTES) as out:
        writeJson(out, exported)
        out.write(b"\n")
        length = out.tell()
        out.seek(0)
        request.sendFile(
            200,
            out,
            length,
            "application/json",
            (
                ("Content-Disposition", 'attachment; filename="arcade-social-data.json"'),
                ("Cache-Control", "no-store"),
            ),
        )
