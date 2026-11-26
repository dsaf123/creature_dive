import copy
import hashlib
from dataclasses import replace

from engine.config import load_config
from engine.dice import MockDice, RollContext, account_seed
from engine.log import append, genesis_hash
from engine.state import initial_state

import json

from .conftest import FROZEN_PATH, raw_config


def ctx(i: int = 0, tag: str = "t") -> RollContext:
    h = lambda s: hashlib.sha256(f"{tag}/{s}/{i}".encode()).digest()
    return RollContext(seed=h("seed"), log_head=h("head"), dice_value=h("dice"))


def tweaked(frozen=False, **changes):
    """A config with dotted-path overrides, e.g. tweaked(**{"locations.0.encounter_chance_ppm": 0}).

    frozen=True starts from the golden vectors' frozen ruleset instead of the live config.
    """
    raw = json.loads(FROZEN_PATH.read_text()) if frozen else copy.deepcopy(raw_config())
    for path, value in changes.items():
        node = raw
        parts = path.split(".")
        for p in parts[:-1]:
            node = node[int(p)] if isinstance(node, list) else node[p]
        node[parts[-1]] = value
    return load_config(raw)


class Game:
    """Test driver: plays actions through the real log path."""

    def __init__(self, config, account="test"):
        self.config = config
        self.seed = account_seed(account)
        self.dice = MockDice()
        self.state = initial_state()
        self.head = genesis_hash(config.ruleset_hash, self.seed)
        self.log = []

    def play(self, action):
        p = append(self.config, self.seed, self.state, self.head, len(self.log), action, self.dice)
        self.log.append(p.entry)
        self.state, self.head = p.state, p.head
        return self.state


def with_state(state, **changes):
    return replace(state, **changes)
