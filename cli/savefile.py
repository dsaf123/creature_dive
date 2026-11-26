"""Saves on disk. A save is (ruleset_hash, seed, log); state is always replayed."""

import os
from pathlib import Path

from engine import canonical
from engine.config import Config
from engine.dice import MockDice, account_seed
from engine.log import Save, append, genesis_hash, load_save, save_from_obj, save_obj
from engine.state import State, initial_state


class Session:
    """One account's save for one ruleset, kept in step with its file."""

    def __init__(self, config: Config, path: Path, seed: bytes, log: list, state: State, head: str):
        self.config = config
        self.path = path
        self.seed = seed
        self.log = log
        self.state = state
        self.head = head
        self.dice = MockDice()

    @classmethod
    def new(cls, config: Config, path: Path, account_id: str) -> "Session":
        seed = account_seed(account_id)
        s = cls(config, path, seed, [], initial_state(), genesis_hash(config.ruleset_hash, seed))
        s.write()
        return s

    @classmethod
    def load(cls, config: Config, path: Path) -> "Session":
        save = save_from_obj(canonical.parse(path.read_text()))
        state, head = load_save(config, save, MockDice())
        return cls(config, path, bytes.fromhex(save.seed), list(save.log), state, head)

    @property
    def random_actions(self) -> int:
        return sum(1 for e in self.log if e.dice_round is not None)

    def play(self, action) -> State:
        """Commit and resolve one action, then write the save. Raises on an invalid action."""
        played = append(self.config, self.seed, self.state, self.head, len(self.log), action, self.dice)
        self.log.append(played.entry)
        self.state, self.head = played.state, played.head
        self.write()
        return self.state

    def write(self) -> None:
        save = Save(ruleset_hash=self.config.ruleset_hash, seed=self.seed.hex(), log=tuple(self.log))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_bytes(canonical.encode(save_obj(save)) + b"\n")
        os.replace(tmp, self.path)
