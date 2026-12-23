# @author Daniel McCoy Stephenson
"""One HTTP request and its answer: reading, limits, and writing. It knows no route."""

import http.server
import json
import shutil
from urllib.parse import parse_qs, urlparse

from arcade_social import __version__, pages
from arcade_social.web.errors import ApiError
from arcade_social.web.patterns import rejectConstant

MAX_JSON_BYTES = 16 * 1024
MAX_FORM_BYTES = 8 * 1024
# Room in an upload body for the fields around the save file itself.
UPLOAD_OVERHEAD_BYTES = 64 * 1024


class Exchange(http.server.BaseHTTPRequestHandler):
    """`social` is set on the subclass that makeHandler builds."""

    social = None
    server_version = "arcade-social/" + __version__
    sys_version = ""
    protocol_version = "HTTP/1.1"
    # A client that stops sending mid-request frees its thread after this.
    timeout = 30

    @property
    def config(self):
        return self.social.config

    def begin(self):
        """Reset per request: one handler serves a whole keep-alive connection."""
        self.outCookies = []
        self.cors = []
        self.session = None
        self.sessionKnown = False
        self.bodyRead = False
        self.csrfToken = None

    def log_message(self, *args):
        pass  # no access log: it would hold IP addresses

    def send(self, status, body, contentType, headers=()):
        self._sendHeaders(status, len(body), contentType, headers)
        if self.command != "HEAD":
            self.wfile.write(body)

    def sendFile(self, status, source, length, contentType, headers=()):
        """_send for a body in a binary file of known length, copied in chunks."""
        self._sendHeaders(status, length, contentType, headers)
        if self.command != "HEAD":
            shutil.copyfileobj(source, self.wfile, 64 * 1024)

    def _sendHeaders(self, status, length, contentType, headers):
        self.send_response(status)
        self.send_header("Content-Type", contentType)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in self.cors:
            self.send_header(name, value)
        for name, value in headers:
            self.send_header(name, value)
        for cookie in self.outCookies:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()

    def json(self, status, payload, headers=(), cache="no-store"):
        body = (json.dumps(payload, sort_keys=True) + "\n").encode("utf-8")
        self.send(status, body, "application/json", tuple(headers) + (("Cache-Control", cache),))

    def html(self, status, body, headers=()):
        self.send(
            status,
            body,
            "text/html; charset=utf-8",
            tuple(headers)
            + (
                ("Content-Security-Policy", pages.csp(self.social.formTargets())),
                ("X-Frame-Options", "DENY"),
                # same-origin, not no-referrer: under no-referrer a browser
                # sends "Origin: null" with the page's own form POSTs, and
                # the form check (which needs this origin) would refuse them.
                ("Referrer-Policy", "same-origin"),
                ("Cache-Control", "no-store"),
            ),
        )

    def redirect(self, location, status=303):
        self.send(
            status, b"", "text/plain; charset=utf-8", (("Location", location), ("Cache-Control", "no-store"))
        )

    def _query(self):
        return parse_qs(urlparse(self.path).query, keep_blank_values=True)

    def param(self, name, default=None):
        values = self._query().get(name)
        return values[0] if values else default

    def contentLength(self):
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            raise ApiError(411, "Content-Length is required")
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self.close_connection = True
            raise ApiError(400, "bad Content-Length")
        if length < 0:
            self.close_connection = True
            raise ApiError(400, "bad Content-Length")
        return length

    def readBody(self, limit):
        length = self.contentLength()
        if length > limit:
            self.close_connection = True
            raise ApiError(413, "the body is larger than %d bytes" % limit)
        self.bodyRead = True
        return self.rfile.read(length) if length else b""

    def drain(self):
        if self.bodyRead:
            return
        self.bodyRead = True
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self.close_connection = True
            return
        if 0 < length <= 64 * 1024:
            self.rfile.read(length)
        elif length:
            self.close_connection = True

    def jsonBody(self, allowed):
        raw = self.readBody(MAX_JSON_BYTES)
        if not raw.strip():
            return {}
        try:
            payload = json.loads(raw.decode("utf-8"), parse_constant=rejectConstant)
        except (ValueError, UnicodeError):
            raise ApiError(400, "the body is not valid JSON")
        if not isinstance(payload, dict):
            raise ApiError(400, "the body must be a JSON object")
        unknown = sorted(set(payload) - set(allowed))
        if unknown:
            raise ApiError(400, "unknown field(s): %s" % ", ".join(unknown))
        return payload

    def intParam(self, name, default, low, high):
        raw = self.param(name)
        if raw is None:
            return default
        if not raw.isdigit() or not low <= int(raw) <= high:
            raise ApiError(400, "%s must be a whole number from %d to %d" % (name, low, high))
        return int(raw)

    def clientIp(self):
        if self.config.trustForwardedFor:
            forwarded = self.headers.get("X-Forwarded-For") or ""
            # The right-most entry is the one the trusted proxy (Traefik)
            # added; anything to its left is client-supplied.
            last = forwarded.split(",")[-1].strip()
            if last:
                return last
        return self.client_address[0]

    def limit(self, limit, key):
        wait = self.social.limiter.hit(limit, key)
        if wait:
            raise ApiError(429, "too many requests; try again later", headers=(("Retry-After", str(wait)),))
