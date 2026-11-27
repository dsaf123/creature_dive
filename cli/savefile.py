"""Saves on disk. A save is (ruleset_hash, seed, log); state is always replayed.

A save plays with mock dice unless the Session is given `public`, a
ledger.stamps.PublicDice: then every random action is timestamped by the
relay before it resolves, its dice come from drand, and the stamps are kept
beside the save. This module never imports ledger/, so the text client and
mock-dice saves need nothing beyond the standard library.
"""

import os
from pathlib import Path

from engine import canonical
from engine.config import Config
from engine.dice import IndexRounds, MockDice, account_seed
from engine.errors import LogError
from engine.legal import legal_actions
from engine.log import Save, append, genesis_hash, load_save, save_from_obj, save_obj
from engine.rules import is_random
from engine.state import State, initial_state


class EntryRounds:
    """Rounds read back from a log that has already been checked."""

    def __init__(self, log):
        self.rounds = {e.index: e.dice_round for e in log}

    def assign(self, entry_index: int) -> int:
        return self.rounds[entry_index]


class _OneRound:
    def __init__(self, index: int, round_: int):
        self.index, self.round = index, round_

    def assign(self, entry_index: int) -> int:
        if entry_index != self.index:
            raise LogError(f"no round for entry {entry_index}")
        return self.round


class Session:
    """One account's save for one ruleset, kept in step with its file."""

    def __init__(self, config: Config, path: Path, seed: bytes, log: list, state: State, head: str,
                 public=None, stamps: dict | None = None):
        self.config = config
        self.path = path
        self.seed = seed
        self.log = log
        self.state = state
        self.head = head
        self.public = public
        self.stamps = stamps or {}
        self.dice = public.dice if public else MockDice()

    @property
    def genesis(self) -> str:
        return genesis_hash(self.config.ruleset_hash, self.seed)

    @classmethod
    def new(cls, config: Config, path: Path, account_id: str, public=None) -> "Session":
        seed = account_seed(account_id)
        genesis = genesis_hash(config.ruleset_hash, seed)
        s = cls(config, path, seed, [], initial_state(), genesis, public)
        if public:
            s.stamps = {"genesis": public.stamp_genesis(genesis), "stamps": []}
        s.write()
        return s

    @classmethod
    def load(cls, config: Config, path: Path, public=None) -> "Session":
        save = save_from_obj(canonical.parse(path.read_text()))
        seed = bytes.fromhex(save.seed)
        stamped = public.has_stamps(path) if public else _has_stamps(path)
        if stamped and not public:
            raise LogError("this save plays with public dice; start with --dice public")
        if public and not stamped:
            raise LogError("this save plays with mock dice; start without --dice public")
        if public:
            data = public.load_stamps(path)
            data["stamps"] = [s for s in data["stamps"] if s["index"] < len(save.log)]  # a write cut short
            state, head = load_save(config, save, public.dice, public.rounds(data))
            problems = public.check(data, save.log, genesis_hash(config.ruleset_hash, seed))
            if problems:
                raise LogError("the save's timestamps don't check out: " + "; ".join(problems[:3]))
            return cls(config, path, seed, list(save.log), state, head, public, data)
        state, head = load_save(config, save, MockDice())
        return cls(config, path, seed, list(save.log), state, head)

    @property
    def random_actions(self) -> int:
        return sum(1 for e in self.log if e.dice_round is not None)

    def rounds(self):
        """The rounds this save's log was played with, for replaying it."""
        return EntryRounds(self.log) if self.public else IndexRounds()

    def play(self, action) -> State:
        """Commit and resolve one action, then write the save. Raises on an invalid action.

        With public dice, a random action is timestamped first, which takes a
        few seconds, and only a legal action is ever sent to the relay."""
        index = len(self.log)
        rounds, stamp = IndexRounds(), None
        if self.public and is_random(self.state, action):
            if action not in legal_actions(self.config, self.state):
                raise LogError("that action isn't legal here")
            stamp = self.public.stamp(index, self.head, action)
            rounds = _OneRound(index, stamp["dice_round"])
        played = append(self.config, self.seed, self.state, self.head, index, action, self.dice, rounds)
        if stamp:
            self.stamps["stamps"].append(stamp)
        self.log.append(played.entry)
        self.state, self.head = played.state, played.head
        self.write()
        return self.state

    def write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.public:  # stamps first: a stamp without its entry is dropped on load
            self.public.write_stamps(self.path, self.stamps)
        save = Save(ruleset_hash=self.config.ruleset_hash, seed=self.seed.hex(), log=tuple(self.log))
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_bytes(canonical.encode(save_obj(save)) + b"\n")
        os.replace(tmp, self.path)


def _has_stamps(path: Path) -> bool:
    return path.with_name(path.stem + ".stamps.json").exists()
