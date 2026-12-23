"""The operator's numbers page, against a stand-in for arcade."""

import http.server
import json
import threading

import pytest

from helpers import Env


class Arcade(object):
    """Keeps what it was sent and answers with `status` and a small page."""

    def __init__(self):
        self.asked, self.status = [], 200
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                outer.asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(outer.status)
                self.end_headers()
                self.wfile.write(b"<h1>The arcade, now</h1>")

            def log_message(self, *args):
                pass

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/numbers" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def play(tmp_path):
    arcade = Arcade()
    env = Env(tmp_path, numbersUrl=arcade.url)
    yield env, arcade
    env.stop()
    arcade.stop()


def test_an_operator_sees_arcades_page(play):
    env, arcade = play
    fan = env.player("fan")
    fan.api("POST", "/v1/scores/most-money", payload={"value": 5})
    response = env.player("boss").request("GET", "/numbers")
    assert response.status == 200 and "The arcade, now" in response.text
    assert response.header("Cache-Control") == "no-store"
    assert "default-src 'none'" in response.header("Content-Security-Policy")
    (sent,) = arcade.asked
    assert sorted(sent) == ["format", "from_day", "games", "made_at", "to_day"]
    assert list(sent["games"]["fishe"].values()) == [{"scores": 1}]
    assert "fan" not in json.dumps(sent).lower()


def test_nobody_else_does(play):
    env, arcade = play
    stranger = env.client().request("GET", "/numbers")
    assert stranger.status == 303 and stranger.header("Location").startswith("/signin?return=")
    fan = env.player("fan")
    seen, unknown = fan.request("GET", "/numbers"), fan.request("GET", "/nosuch")
    assert (seen.status, seen.text) == (unknown.status, unknown.text) and seen.status == 404
    assert arcade.asked == []


def test_an_arcade_that_does_not_answer_is_said_plainly(play):
    env, arcade = play
    boss = env.player("boss")
    arcade.status = 500
    assert boss.request("GET", "/numbers").status == 502
    arcade.stop()
    response = boss.request("GET", "/numbers")
    assert response.status == 502 and "gave no answer" in response.text


def test_without_the_setting_there_is_no_such_page(tmp_path):
    env = Env(tmp_path)
    try:
        assert env.client().request("GET", "/numbers").status == 404
        assert env.player("boss").request("GET", "/numbers").status == 404
    finally:
        env.stop()
