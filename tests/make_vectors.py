"""Generate the golden test vectors. Run once, then freeze.

    python -m tests.make_vectors          # check that the frozen vectors still match
    python -m tests.make_vectors --write  # (re)write them: only when a rule changed on purpose

Each scenario plays a scripted policy against the frozen ruleset in
tests/vectors/ruleset.json (the trainer scenarios use
tests/vectors/ruleset-trainers.json, a frozen copy of the config from when
trainers and items were added) and records the actions it took. The recorded
actions are the vector; the policy only exists to find interesting ones.
"""

import json
import random
import shutil
import sys
from pathlib import Path

from engine import canonical
from engine.actions import (
    Bank, Catch, ChooseStarter, Enter, Exit, PrepareMoves, Search, SetParty, StepDown, StepUp,
    Switch, UseItem, UseMove, action_obj,
)
from engine.config import parse_config
from engine.dice import MockDice, account_seed, roll, RollContext
from engine.legal import legal_actions
from engine.log import append, genesis_hash
from engine.state import fighters, initial_state, max_hp, state_hash

ROOT = Path(__file__).resolve().parent.parent
VECTORS = ROOT / "tests" / "vectors"
RULESET = VECTORS / "ruleset.json"
TRAINER_RULESET = VECTORS / "ruleset-trainers.json"


class Recorder:
    def __init__(self, config, account):
        self.config = config
        self.seed = account_seed(account)
        self.state = initial_state()
        self.head = genesis_hash(config.ruleset_hash, self.seed)
        self.actions = []

    def play(self, action):
        p = append(self.config, self.seed, self.state, self.head, len(self.actions), action, MockDice())
        self.state, self.head = p.state, p.head
        self.actions.append(action)

    def fight(self, rng, catch_below_pct=0):
        """Resolve battles until back in dive_idle (or town)."""
        while self.state.phase in ("battle", "battle_forced_switch"):
            legal = legal_actions(self.config, self.state)
            wild = self.state.battle.wild
            from engine.state import max_hp

            if Catch() in legal and wild.hp * 100 < catch_below_pct * max_hp(self.config, wild):
                self.play(Catch())
            else:
                moves = [a for a in legal if type(a) is UseMove] or legal
                self.play(rng.choice(moves))


def scenario_town(config):
    r = Recorder(config, "vector-town")
    r.play(ChooseStarter(2))
    c = r.state.bank[0]
    r.play(PrepareMoves(c.id, (c.known[-1],)))
    r.play(SetParty((c.id,)))
    r.play(Enter(0))
    r.play(Bank())
    r.play(Exit())
    return r, "Starter, move prep, party, enter, bank and exit: no dice used."


def scenario_dive(config):
    r = Recorder(config, "vector-dive")
    rng = random.Random(1)
    r.play(ChooseStarter(1))
    r.play(Enter(0))
    for target in (3, 0):
        while r.state.depth != target and r.state.phase == "dive_idle":
            r.play(StepDown() if r.state.depth < target else StepUp())
            r.fight(rng)
    for _ in range(4):
        if r.state.phase == "dive_idle":
            r.play(Search())
            r.fight(rng)
    return r, "A short dive to depth 3 and back, with battles and searches in place."


def scenario_catch_and_bank(config):
    r = Recorder(config, "vector-catch")
    rng = random.Random(2)
    r.play(ChooseStarter(3))
    r.play(Enter(0))
    while len(r.state.carry) < 2:
        if r.state.phase != "dive_idle":
            break
        r.play(Search())
        r.fight(rng, catch_below_pct=100)
    if r.state.phase == "dive_idle":
        r.play(Bank())
        r.play(Exit())
        r.play(SetParty(tuple(c.id for c in r.state.bank)))
        r.play(Enter(0))
        for _ in range(3):
            if r.state.phase == "dive_idle":
                r.play(StepDown())
                r.fight(rng)
    return r, "Catch two creatures, bank them, put them in the party and dive again."


def scenario_loss(config):
    r = Recorder(config, "vector-loss")
    rng = random.Random(3)
    r.play(ChooseStarter(1))
    r.play(Enter(0))
    while True:
        r.play(StepDown())
        r.fight(rng, catch_below_pct=30)
        if r.state.depth == 0 and r.state.chain == 0 and len(r.actions) > 3:
            break
    return r, "Greedy descent until the party is wiped out, then restored at depth 0."


def scenario_forced_switch(config):
    r = Recorder(config, "vector-switch")
    rng = random.Random(4)
    r.play(ChooseStarter(2))
    r.play(Enter(0))
    seen = False
    while not seen:
        if r.state.phase == "dive_idle":
            if r.state.carry and r.state.depth > 0:
                r.play(StepUp())
            elif r.state.carry:
                r.play(Bank())
                if len(r.state.bank) >= 3:
                    r.play(Exit())
                    r.play(SetParty(tuple(c.id for c in r.state.bank[:4])))
                    r.play(Enter(0))
            else:
                r.play(StepDown())
        while r.state.phase in ("battle", "battle_forced_switch"):
            seen |= r.state.phase == "battle_forced_switch"
            legal = legal_actions(config, r.state)
            if r.state.phase == "battle" and Catch() in legal and len(r.state.bank) < 3:
                r.play(Catch())
            else:
                r.play(rng.choice(legal))
    return r, "Build a party of several fighters and play until a forced switch happens."


def scenario_travel(config):
    r = Recorder(config, "vector-travel")
    rng = random.Random(6)
    r.play(ChooseStarter(3))
    for loc in config.locations[1:3]:
        r.play(Enter(loc.id))
        for _ in range(6):
            if r.state.phase != "dive_idle":
                break
            r.play(StepDown() if r.state.depth < 2 else Search())
            r.fight(rng, catch_below_pct=60)
        while r.state.phase == "dive_idle" and r.state.depth > 0:
            r.play(StepUp())
            r.fight(rng)
        if r.state.phase == "dive_idle":
            r.play(Bank())
            r.play(Exit())
    return r, "Visit the other locations: their own levels and species, and a fresh chain in each."


def scenario_long(config):
    r = Recorder(config, "vector-long")
    rng = random.Random(5)
    r.play(ChooseStarter(1))
    while len(r.actions) < 3000:
        s = r.state
        if s.phase == "town" and len(s.bank) > 1 and rng.random() < 0.5:
            ids = [c.id for c in s.bank]
            r.play(SetParty(tuple(rng.sample(ids, min(len(ids), rng.randint(1, 8))))))
            continue
        if s.phase in ("town", "dive_idle") and rng.random() < 0.05:
            c = rng.choice(fighters(s))
            r.play(PrepareMoves(c.id, tuple(rng.sample(c.known, rng.randint(1, min(4, len(c.known)))))))
            continue
        legal = legal_actions(config, s)
        a = rng.choice(legal)
        if s.phase == "dive_idle" and s.carry:
            a = StepUp() if s.depth > 0 else Bank()
        r.play(a)
    return r, "A long random session: several dives, parties and move swaps."


def scenario_trainers(config):
    """Forest dives below the trainer depth: trainer battles, item drops and item uses."""
    r = Recorder(config, "vector-trainers")
    rng = random.Random(7)
    r.play(ChooseStarter(1))
    r.play(Enter(0))
    floor = config.locations[0].trainers.min_depth
    seen = set()  # play until every case has happened at least once
    while seen != {"trainer", "team of 2", "item in battle", "item outside"} and len(r.actions) < 3000:
        s = r.state
        if s.phase in ("battle", "battle_forced_switch"):
            if s.battle.trainer:
                seen.add("trainer")
                if s.battle.bench:
                    seen.add("team of 2")
            legal = legal_actions(config, s)
            items = [a for a in legal if type(a) is UseItem]
            if items and rng.random() < 0.5:
                seen.add("item in battle")
                r.play(items[0])
            else:
                r.play(rng.choice([a for a in legal if type(a) in (UseMove, Switch)]))
            continue
        items = [a for a in legal_actions(config, s) if type(a) is UseItem]
        low = 3 * sum(c.hp for c in fighters(s)) < sum(max_hp(config, c) for c in fighters(s))
        if items and low:
            seen.add("item outside")
            r.play(items[0])
        elif low:
            r.play(StepUp() if s.depth > 0 else Bank())
        elif s.depth < floor + 1:
            r.play(StepDown())
        else:
            r.play(Search())
    assert len(seen) == 4, seen
    return r, "Forest dives past the trainer depth: trainer battles, item drops, and items used in and out of battle."


SCENARIOS = {
    "town": scenario_town,
    "dive": scenario_dive,
    "catch_and_bank": scenario_catch_and_bank,
    "loss": scenario_loss,
    "forced_switch": scenario_forced_switch,
    "travel": scenario_travel,
    "long_session": scenario_long,
    "trainers": scenario_trainers,
}
USES_TRAINER_RULESET = {"trainers"}


def primitives() -> dict:
    """Low-level values a port should check first."""
    h = lambda s: canonical.sha256_hex(s.encode())
    ctx = RollContext(
        seed=account_seed("alice"), log_head=bytes.fromhex(h("head")), dice_value=MockDice().value(1)
    )
    return {
        "description": "Primitive values: canonical encoding, seeds, mock dice and rolls.",
        "canonical": [
            {"value": {"b": [1, 2], "a": {"y": False, "x": True}, "c": "text"},
             "encoded": canonical.encode({"b": [1, 2], "a": {"y": False, "x": True}, "c": "text"}).decode()},
        ],
        "account_seeds": {name: account_seed(name).hex() for name in ("", "alice", "bob")},
        "mock_dice": {str(r): MockDice().value(r).hex() for r in (0, 1, 2, 1000, 2**32)},
        "rolls": {
            "seed": ctx.seed.hex(), "log_head": ctx.log_head.hex(), "dice_value": ctx.dice_value.hex(),
            "results": [
                {"label": label, "n": n, "value": roll(ctx, label, n)}
                for label, n in (
                    ("encounter", 1_000_000), ("rarity", 1_000_000), ("species", 5), ("t1/player/spread", 150_001),
                    ("t7/wild/move", 3), ("one", 1), ("big", 2**63 + 1), ("max", 2**64 - 1),
                )
            ],
        },
    }


def build() -> dict[str, dict]:
    base = parse_config(RULESET.read_text())
    trainer = parse_config(TRAINER_RULESET.read_text())
    out = {"primitives": primitives()}
    for name, fn in SCENARIOS.items():
        config = trainer if name in USES_TRAINER_RULESET else base
        r, description = fn(config)
        out[name] = {
            "description": description,
            "ruleset_hash": config.ruleset_hash,
            "seed": r.seed.hex(),
            "actions": [action_obj(a) for a in r.actions],
            "expected_log_head": r.head,
            "expected_state_hash": state_hash(r.state),
        }
    return out


def main() -> None:
    write = "--write" in sys.argv
    if write and not RULESET.exists():
        shutil.copy(ROOT / "config" / "prototype.json", RULESET)
    vectors = build()
    changed = []
    for name, v in vectors.items():
        path = VECTORS / f"{name}.json"
        text = json.dumps(v, indent=1) + "\n"
        if not path.exists() or path.read_text() != text:
            changed.append(name)
            if write:
                path.write_text(text)
    for name in vectors:
        if name != "primitives":
            v = vectors[name]
            print(f"{name:16} {len(v['actions']):5} actions  head {v['expected_log_head'][:16]}")
    print("changed:", changed or "none", "(written)" if write and changed else "")


if __name__ == "__main__":
    main()
