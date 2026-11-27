"""Frozen golden vectors. If one of these fails, a rule has changed.

Regenerate only on purpose, with `python -m tests.make_vectors --write`, and
call the change out explicitly.
"""

import hashlib
import json
from pathlib import Path

import pytest

from engine import canonical
from engine.actions import action_from_obj, action_obj
from engine.config import parse_config
from engine.dice import MockDice, RollContext, account_seed, roll
from engine.log import append, genesis_hash, replay
from engine.state import initial_state, state_hash

VECTORS = Path(__file__).resolve().parent / "vectors"
RULESET = parse_config((VECTORS / "ruleset.json").read_text())
# Vectors for trainers and items use a later frozen ruleset; each vector names its ruleset by hash.
RULESETS = {c.ruleset_hash: c for c in (RULESET, parse_config((VECTORS / "ruleset-trainers.json").read_text()))}
NAMES = sorted(p.stem for p in VECTORS.glob("*.json") if not p.stem.startswith("ruleset") and p.stem != "primitives")


def test_vector_set_is_complete():
    assert {"town", "dive", "catch_and_bank", "loss", "forced_switch", "travel", "long_session", "trainers"} <= set(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_vector(name):
    v = json.loads((VECTORS / f"{name}.json").read_text())
    assert set(v) == {"description", "ruleset_hash", "seed", "actions", "expected_log_head", "expected_state_hash"}
    config = RULESETS[v["ruleset_hash"]]
    seed = bytes.fromhex(v["seed"])
    state, head, log = initial_state(), genesis_hash(config.ruleset_hash, seed), []
    for i, raw in enumerate(v["actions"]):
        action = action_from_obj(raw)
        assert action_obj(action) == raw
        played = append(config, seed, state, head, i, action, MockDice())
        state, head = played.state, played.head
        log.append(played.entry)
    assert head == v["expected_log_head"]
    assert state_hash(state) == v["expected_state_hash"]
    replayed, replay_head = replay(config, seed, log, MockDice())
    assert replay_head == head and state_hash(replayed) == v["expected_state_hash"]


def test_primitives():
    p = json.loads((VECTORS / "primitives.json").read_text())
    for case in p["canonical"]:
        assert canonical.encode(case["value"]).decode() == case["encoded"]
    for name, seed in p["account_seeds"].items():
        assert account_seed(name).hex() == seed
        assert seed == hashlib.sha256(("account:" + name).encode()).hexdigest()
    for r, value in p["mock_dice"].items():
        assert MockDice().value(int(r)).hex() == value
    rolls = p["rolls"]
    ctx = RollContext(
        seed=bytes.fromhex(rolls["seed"]),
        log_head=bytes.fromhex(rolls["log_head"]),
        dice_value=bytes.fromhex(rolls["dice_value"]),
    )
    for case in rolls["results"]:
        assert roll(ctx, case["label"], case["n"]) == case["value"]
