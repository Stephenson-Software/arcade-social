# @author Daniel McCoy Stephenson
"""The layers stay apart, the real adapters and the stand-ins answer the ports, and nothing gets past the gate."""

import ast
import inspect
import pathlib
import re

import core_fakes as fakes
import pytest
from helpers import FISHE, HALL_ARCADE, PORTAL, SERVICE

from arcade_social import ports
from arcade_social.adapters.stored_names import StoredNames
from arcade_social.presence import Presence
from arcade_social.ratelimit import RateLimiter
from arcade_social.saves_store import SavesStore
from arcade_social.store import Store
from arcade_social.userauth import UserAuthClient
from arcade_social.web.api import HANDLERS
from arcade_social.web.routes import ADMIN_READ, ADMIN_WRITE, HALL_ROUTES, PRIVATE, ROUTES, WRITE

SRC = pathlib.Path(__file__).resolve().parent.parent / "src" / "arcade_social"
# What the rules may use besides themselves: pure values, and dates as text.
CORE_MAY = ("arcade_social.core", "arcade_social.displaynames", "math", "re", "time.gmtime", "time.strftime")
WEB_MAY_NOT = ("sqlite3", "arcade_social.store", "arcade_social.saves_store", "arcade_social.userauth")


def imports(source):
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found |= set(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found |= set("%s.%s" % (node.module, alias.name) for alias in node.names)
    return found


def within(name, allowed):
    return any(name == a or name.startswith(a + ".") for a in allowed)


def outside(source):
    calls = re.findall(r"(?m)(?<![\w.])(print|open|log)\(", source)
    return sorted(name for name in imports(source) if not within(name, CORE_MAY)) + calls


@pytest.mark.parametrize("path", sorted((SRC / "core").glob("*.py")), ids=lambda p: p.name)
def test_the_rules_reach_nothing_outside(path):
    assert outside(path.read_text(encoding="utf-8")) == []


def test_that_check_can_fail():
    source = "import sqlite3\nfrom time import time\nfrom arcade_social.web import guard\nprint(1)\n"
    assert outside(source) == ["arcade_social.web.guard", "sqlite3", "time.time", "print"]


@pytest.mark.parametrize("path", sorted((SRC / "web").rglob("*.py")), ids=lambda p: p.name)
def test_the_web_layer_opens_no_store_and_no_client_of_its_own(path):
    assert [name for name in imports(path.read_text(encoding="utf-8")) if within(name, WEB_MAY_NOT)] == []


@pytest.mark.parametrize("path", sorted((SRC / "ports").glob("[a-z]*.py")), ids=lambda p: p.name)
def test_one_interface_per_port_and_no_imports(path):
    source = path.read_text(encoding="utf-8")
    assert len([n for n in ast.parse(source).body if isinstance(n, ast.ClassDef)]) == 1 and not imports(
        source
    )


@pytest.mark.parametrize(
    "port, real, fake",
    [
        (ports.Accounts, UserAuthClient, fakes.FakeAccounts),
        (ports.LikeStore, Store, fakes.FakeStore),
        (ports.ModerationStore, Store, fakes.FakeStore),
        (ports.NameBook, StoredNames, fakes.FakeNames),
        (ports.PlayerStore, Store, fakes.FakeStore),
        (ports.PoseBoard, Presence, fakes.FakePoses),
        (ports.RateLimit, RateLimiter, fakes.FakeLimits),
        (ports.SavesVault, SavesStore, fakes.FakeVault),
        (ports.ScoreStore, Store, fakes.FakeStore),
    ],
    ids=lambda x: x.__name__,
)
def test_the_real_one_and_the_stand_in_fit_the_port(port, real, fake):
    calls = [name for name in vars(port) if not name.startswith("_")]
    assert calls
    for name in calls:
        wanted = inspect.signature(getattr(port, name))
        assert inspect.signature(getattr(real, name)) == wanted, name
        assert inspect.signature(getattr(fake, name)) == wanted, name


EXAMPLE = {"entry": "1", "version": "1", "username": "pat", "slug": "fishe", "store": "fishe-saves"}
EXAMPLE.update(board="most-money", achievement="first-catch")


def example(pattern):
    return re.sub(r"\(\?P<(\w+)>(?:\[[^\]]*\]|[^)])*\)", lambda m: EXAMPLE[m.group(1)], pattern).strip("^$")


def test_every_route_has_its_function():
    assert set(HANDLERS) == set(name for _, _, name, _ in ROUTES)


@pytest.mark.parametrize("method, pattern, name, access", ROUTES, ids=[r[2] for r in ROUTES])
def test_no_route_gets_past_the_gate(env, monkeypatch, method, pattern, name, access):
    """The gate alone: every route's own code is replaced by one that only says it was reached."""
    monkeypatch.setitem(
        HANDLERS, name, lambda request, caller, **groups: request.json(200, {"reached": name})
    )
    path = example(pattern)
    operator, ann = env.player("boss", "The Boss"), env.player("ann")

    def reached(client, origin, headers=None, contentType="application/json"):
        sent = {"X-Play-Client": "1", "Content-Type": contentType} if headers is None else headers
        response = client.request(
            method, path, origin=origin, body="{}" if method != "GET" else None, headers=sent
        )
        assert (response.status == 200) == (b"reached" in response.body)
        return response.status == 200

    admin = access in (ADMIN_READ, ADMIN_WRITE)
    good = (operator, SERVICE) if admin else (ann, FISHE)
    assert reached(*good)
    if access in (WRITE, ADMIN_WRITE):
        assert not reached(*good, headers={"Content-Type": "application/json"})
        assert not reached(*good, contentType="text/plain")
        assert not reached(good[0], None)
    if access in (PRIVATE, WRITE):
        for origin in (None, "null", "https://evil.test", SERVICE):
            assert not reached(ann, origin)
        assert reached(ann, PORTAL)
        assert reached(ann, HALL_ARCADE) == (name in HALL_ROUTES)
    if admin:
        assert not reached(ann, SERVICE) and not reached(env.client(), SERVICE)
        assert not reached(operator, FISHE) and not reached(operator, PORTAL)
