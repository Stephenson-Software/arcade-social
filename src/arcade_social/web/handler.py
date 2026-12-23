# @author Daniel McCoy Stephenson
"""Which part answers a request, and what happens when it cannot."""

import json
import traceback
from urllib.parse import unquote, urlparse

from arcade_social import __version__, pages
from arcade_social.config import log
from arcade_social.core.identity import Unavailable
from arcade_social.web import account, api
from arcade_social.web.errors import ApiError
from arcade_social.web.exchange import Exchange


class Handler(Exchange):
    def do_GET(self):
        self._dispatch()

    def do_HEAD(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch()

    def do_DELETE(self):
        self._dispatch()

    def do_PUT(self):
        self._dispatch()

    def do_PATCH(self):
        self._dispatch()

    def do_OPTIONS(self):
        self._dispatch()

    def _dispatch(self):
        self.begin()
        try:
            path = unquote(urlparse(self.path).path)
            if path == "/healthz" and self.command in ("GET", "HEAD"):
                self.send(200, b"ok\n", "text/plain; charset=utf-8")
            elif path == "/version.json" and self.command in ("GET", "HEAD"):
                # The version of the code this process runs, so a deploy can
                # be verified by the version it reports. No sign-in needed.
                body = json.dumps({"version": __version__}).encode("utf-8")
                self.send(200, body, "application/json", (("Cache-Control", "no-store"),))
            elif path.startswith("/v1/") or path == "/v1":
                api.answer(self, path)
            else:
                account.answer(self, path)
        except ApiError as e:
            self.drain()
            payload = {"error": e.message}
            payload.update(e.extra)
            self.json(e.status, payload, headers=e.headers)
        except Unavailable as e:
            log("UserAuth unavailable: %s" % e)
            self.drain()
            if self.path.startswith("/v1"):
                self.json(503, {"error": "sign-in is unavailable right now; try again shortly"})
            else:
                self.html(
                    503,
                    pages.message(
                        "Sign-in is unavailable",
                        "Please try again in a minute.",
                        self.config.defaultReturn,
                        "Back to the games",
                    ),
                )
        except Exception:
            log(
                "unhandled error on %s %s:\n%s"
                % (self.command, self.path.split("?")[0], traceback.format_exc())
            )
            self.close_connection = True
            try:
                self.json(500, {"error": "internal error"})
            except Exception:
                pass
