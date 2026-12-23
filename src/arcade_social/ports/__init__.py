# @author Daniel McCoy Stephenson
"""What the rules need from outside, one interface per file. Nothing inherits from these: an object fits a port when
it answers the same calls, and tests/test_core_ports.py checks that the real ones and the stand-ins do. `Store` in
store.py fits four of them."""

from arcade_social.ports.accounts import Accounts
from arcade_social.ports.like_store import LikeStore
from arcade_social.ports.moderation_store import ModerationStore
from arcade_social.ports.name_book import NameBook
from arcade_social.ports.player_store import PlayerStore
from arcade_social.ports.pose_board import PoseBoard
from arcade_social.ports.rate_limit import RateLimit
from arcade_social.ports.saves_vault import SavesVault
from arcade_social.ports.score_store import ScoreStore

__all__ = [
    "Accounts",
    "LikeStore",
    "ModerationStore",
    "NameBook",
    "PlayerStore",
    "PoseBoard",
    "RateLimit",
    "SavesVault",
    "ScoreStore",
]
