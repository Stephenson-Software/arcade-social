# @author Daniel McCoy Stephenson
"""The rules on their own, with every port replaced."""

import types

import pytest
from core_fakes import FakeAccounts, FakeLimits, FakeNames, FakePoses, FakeStore, FakeVault, player

from arcade_social.boards import Board
from arcade_social.core import limits as L
from arcade_social.core import refused as why
from arcade_social.core.accounts import AccountRules
from arcade_social.core.hall import HallRules
from arcade_social.core.likes import LikeRules
from arcade_social.core.moderation import ModerationRules, accountName
from arcade_social.core.names import TAKEN, TOO_SOON, NameProblem
from arcade_social.core.refused import Refused
from arcade_social.core.scores import ScoreRules, scoreValue

BOARD = types.SimpleNamespace(id="money", min=0, max=100, maxPerHour=5, integer=True, order="desc")
CONFIG = types.SimpleNamespace(operators=("boss",), nameChangeDays=30, nameHoldDays=90)


def refusal(function, *arguments):
    with pytest.raises(Refused) as caught:
        function(*arguments)
    return caught.value


def accounts(store=None, users=None, names=None, limits=None, poses=None, vault=None, now=0):
    return AccountRules(
        users or FakeAccounts(ann="Correct-horse-1"),
        store or FakeStore(),
        names or FakeNames(),
        vault or FakeVault(),
        poses or FakePoses(),
        limits or FakeLimits(),
        CONFIG,
        now=lambda: now,
    )


def test_a_score_needs_a_name_before_anything_is_counted():
    store, limits = FakeStore(), FakeLimits()
    assert (
        refusal(ScoreRules(store, limits).submit, player(name=None), "g", BOARD, 5, None).reason
        == why.NEEDS_NAME
    )
    assert not store.scores and not limits.hits


def test_a_score_outside_the_limits_is_logged_and_not_kept():
    store = FakeStore()
    refused = refusal(ScoreRules(store, FakeLimits()).submit, player(), "g", BOARD, 101, None)
    assert (refused.reason, refused.extra) == (why.OUTSIDE_LIMITS, {"min": 0, "max": 100})
    assert store.refused == [(1, "g", "money", 101, "outside min..max")] and not store.scores


def test_the_limits_of_a_board_and_of_a_player_both_say_when_to_retry():
    store = FakeStore()
    store.full = True
    assert refusal(ScoreRules(store, FakeLimits()).submit, player(), "g", BOARD, 5, None).retryAfter == 600
    spent = FakeLimits(L.API_WRITES_PER_PLAYER)
    assert refusal(ScoreRules(FakeStore(), spent).submit, player(), "g", BOARD, 5, None).retryAfter == 7


@pytest.mark.parametrize("bad", [True, "5", None, float("nan"), float("inf"), 5.5, 2**53, -(2**53)])
def test_what_is_not_a_score(bad):
    assert refusal(scoreValue, BOARD, bad).reason == why.INVALID


def test_a_whole_number_board_stores_whole_numbers():
    assert isinstance(scoreValue(BOARD, 5.0), int)


def test_a_hidden_achievement_keeps_its_secret_in_the_public_list_only():
    secret = types.SimpleNamespace(id="secret", title="Found it", description="how", hidden=True)
    declared = types.SimpleNamespace(listAchievements=lambda: [secret], achievement=lambda i: secret)
    rules = ScoreRules(FakeStore(), FakeLimits())
    players, listed = rules.achievements("g", declared)
    assert (players, listed[0]["title"], listed[0]["description"]) == (3, "Hidden achievement", None)
    assert listed[0]["percent"] == 33.3
    rules.unlock(player(), "g", secret)
    assert rules.mine(player(), "g", declared)[1][0]["title"] == "Found it"
    assert rules.mine(None, "g", declared) == ([], [])


def test_likes_of_a_game_that_left_are_not_listed_but_can_be_taken_back():
    rules = LikeRules(FakeStore(), FakeLimits())
    assert rules.like(player(), "old") == 1
    assert rules.counts({"new": 1}) == {} and rules.counts({"old": 1}) == {"old": 1}
    assert rules.unlike(None, "old") == 1 and rules.unlike(player(), "old") == 0


def hall(store, poses=None, on=True, limits=None):
    return HallRules(store, store, poses or FakePoses(), limits or FakeLimits(), isOn=lambda: on)


def test_only_someone_who_asked_to_be_seen_is_seen():
    ann = player()
    store, poses = FakeStore(ann=ann), FakePoses()
    rules = hall(store, poses)
    assert refusal(rules.place, "ann", ann, 0, 0, 0, None, "m").extra == {"presence": "not-opted-in"}
    rules.optIn("ann", ann)
    rules.place("ann", ann, 0, 0, 0, None, "m")
    assert rules.people("m") == [{"name": "Ann A"}] and rules.people("other") == []
    rules.optOut(ann)
    assert not poses.poses and rules.people("m") == []


def test_an_excluded_player_leaves_the_hall_and_cannot_come_back():
    ann = player(hall=True)
    store, poses = FakeStore(ann=ann), FakePoses()
    rules = hall(store, poses)
    rules.place("ann", ann, 0, 0, 0, None, "m")
    ModerationRules(store, store, poses).exclude("ann", None)
    assert not poses.poses
    assert refusal(rules.place, "ann", ann, 0, 0, 0, None, "m").extra == {"presence": "excluded"}
    assert refusal(rules.optIn, "ann", ann).reason == why.FORBIDDEN


def test_switching_the_hall_off_empties_it():
    poses = FakePoses()
    poses.update(1, "Ann A", 0, 0, 0, None, "m")
    refused = refusal(hall(FakeStore(), poses, on=False).requireOn)
    assert (refused.reason, refused.retryAfter, poses.poses) == (why.UNAVAILABLE, 300, {})


def test_a_full_hall_asks_to_retry():
    ann = player(hall=True)
    assert (
        refusal(hall(FakeStore(), FakePoses(room=0)).place, "ann", ann, 0, 0, 0, None, "m").retryAfter == 10
    )


def test_guessing_passwords_is_limited_by_address_and_by_name_before_anyone_is_asked():
    for limit in (L.SIGNIN_PER_IP, L.SIGNIN_PER_USERNAME):
        refused = refusal(accounts(limits=FakeLimits(limit)).signIn, "ann", "Correct-horse-1", "10.0.0.1")
        assert (refused.reason, refused.retryAfter) == (why.TOO_OFTEN, 7)
    limits = FakeLimits()
    accounts(limits=limits).signIn("ANN".lower(), "Correct-horse-1", "10.0.0.1")
    assert limits.hits == [("signin-ip", "10.0.0.1"), ("signin-username", "ann")]


def test_a_wrong_password_and_an_unknown_name_read_the_same():
    rules = accounts()
    wrong, unknown = refusal(rules.signIn, "ann", "no", "ip"), refusal(rules.signIn, "who", "no", "ip")
    assert (
        (wrong.reason, wrong.message) == (unknown.reason, unknown.message) == (why.WRONG_LOGIN, wrong.message)
    )


def test_registering():
    rules = accounts()
    assert rules.register("bob", "Correct-horse-2", "Correct-horse-2", "ip").username == "bob"
    assert refusal(rules.register, "bob", "Correct-horse-2", "Correct-horse-2", "ip").reason == why.TAKEN
    assert refusal(rules.register, "cat", "Correct-horse-2", "other", "ip").reason == why.INVALID
    users = FakeAccounts()
    users.busy = True
    assert accounts(users=users).register("dan", "Correct-horse-2", "Correct-horse-2", "ip") is None


def test_display_names():
    names = FakeNames()
    accounts(names=names).rename("ann", "New Name")
    assert names.saved == [("ann", "New Name")]
    assert "taken" in refusal(accounts(names=FakeNames(NameProblem(TAKEN))).rename, "ann", "New Name").message
    soon = accounts(names=FakeNames(NameProblem(TOO_SOON, 86400000)))
    assert refusal(soon.rename, "ann", "New Name").message.endswith("on 2 January 1970.")
    assert refusal(accounts().rename, "ann", "admin").reason == why.INVALID
    accounts().rename("boss", "admin")


def test_when_a_name_may_next_change():
    changed = player(changedAt=0)
    assert accounts(now=0).nextRename(changed) == "31 January 1970"
    assert accounts(now=30 * 86400000).nextRename(changed) is None


def test_deleting_a_player_takes_the_saves_first():
    store, poses = FakeStore(ann=player()), FakePoses()
    poses.update(1, "Ann A", 0, 0, 0, None, "m")
    accounts(store=store, poses=poses, vault=FakeVault(store.calls)).deletePlayer("ann")
    assert store.calls == ["saves", "player"] and not poses.poses


def test_operator_input():
    assert accountName(" Ann ") == "ann"
    assert refusal(accountName, "a b").reason == why.INVALID
    rules = ModerationRules(FakeStore(), FakeStore(), FakePoses())
    assert refusal(rules.exclude, "ann", "r" * 201).reason == why.INVALID
    for missing in ((rules.entry, 2), (rules.deleteEntry, 2), (rules.unexclude, "ann")):
        assert refusal(*missing).reason == why.MISSING


def test_a_real_board_has_what_the_rules_read():
    assert set(vars(BOARD)) <= set(dir(Board))
