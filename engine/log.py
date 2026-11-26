"""The hash-chained action log, saves, and replay (spec §2.1, §2.3).

entry = {"index", "prev_hash", "action", "dice_round"?}
entry_hash = SHA256(canonical(entry))
genesis prev_hash = SHA256(canonical({"ruleset_hash", "seed"}))

Hashes and the seed are lowercase hex inside JSON and raw 32 bytes in rolls.
"""

from dataclasses import dataclass

from . import canonical
from .actions import Action, action_from_obj, action_obj
from .config import Config
from .dice import DiceSource, IndexRounds, RollContext, RoundAssigner
from .errors import LogError
from .rules import is_random, step
from .schema import Reader
from .state import State, initial_state

MAX_U32 = (1 << 32) - 1


def _hex32(v: object, what: str) -> str:
    if type(v) is not str or len(v) != 64 or any(ch not in "0123456789abcdef" for ch in v):
        raise LogError(f"{what} must be 64 lowercase hex characters")
    return v


@dataclass(frozen=True, slots=True)
class Entry:
    index: int
    prev_hash: str
    action: Action
    dice_round: int | None = None

    def __post_init__(self) -> None:
        if type(self.index) is not int or not 0 <= self.index <= MAX_U32:
            raise LogError("entry index out of range")
        _hex32(self.prev_hash, "prev_hash")
        if self.dice_round is not None and (type(self.dice_round) is not int or self.dice_round < 0):
            raise LogError("dice_round out of range")


def entry_obj(e: Entry) -> dict:
    out = {"index": e.index, "prev_hash": e.prev_hash, "action": action_obj(e.action)}
    if e.dice_round is not None:
        out["dice_round"] = e.dice_round
    return out


def entry_hash(e: Entry) -> str:
    return canonical.hash_obj(entry_obj(e))


def entry_from_obj(raw: object) -> Entry:
    r = Reader(raw, "entry", LogError)
    index = r.int("index", 0, MAX_U32)
    prev = r.value("prev_hash")
    action = action_from_obj(r.value("action"))
    dice_round = r.int("dice_round", 0, (1 << 63) - 1) if r.has("dice_round") else None
    r.done()
    return Entry(index=index, prev_hash=_hex32(prev, "prev_hash"), action=action, dice_round=dice_round)


def genesis_hash(ruleset_hash: str, seed: bytes) -> str:
    return canonical.hash_obj({"ruleset_hash": _hex32(ruleset_hash, "ruleset_hash"), "seed": seed.hex()})


@dataclass(frozen=True, slots=True)
class Played:
    """The result of appending one action: its entry, the new state and head."""

    entry: Entry
    state: State
    head: str


def append(
    config: Config,
    seed: bytes,
    state: State,
    head: str,
    index: int,
    action: Action,
    dice: DiceSource,
    rounds: RoundAssigner = IndexRounds(),
) -> Played:
    """Commit an action at `index` after log head `head`, then resolve it.

    The entry, and so its hash, is fixed before its dice are read.
    """
    random = is_random(state, action)
    entry = Entry(
        index=index,
        prev_hash=head,
        action=action,
        dice_round=rounds.assign(index) if random else None,
    )
    new_head = entry_hash(entry)
    ctx = None
    if random:
        ctx = RollContext(seed=seed, log_head=bytes.fromhex(new_head), dice_value=dice.value(entry.dice_round))
    return Played(entry=entry, state=step(config, state, action, ctx), head=new_head)


def replay(
    config: Config,
    seed: bytes,
    log: tuple[Entry, ...] | list[Entry],
    dice: DiceSource,
    rounds: RoundAssigner = IndexRounds(),
) -> tuple[State, str]:
    """Rebuild the state from a log. Returns (state, log_head)."""
    state = initial_state()
    head = genesis_hash(config.ruleset_hash, seed)
    for i, entry in enumerate(log):
        if entry.index != i:
            raise LogError(f"entry {i} has index {entry.index}")
        if entry.prev_hash != head:
            raise LogError(f"entry {i} doesn't chain to the previous entry")
        played = append(config, seed, state, head, i, entry.action, dice, rounds)
        if played.entry != entry:
            raise LogError(f"entry {i} has the wrong dice_round")
        state, head = played.state, played.head
    return state, head


@dataclass(frozen=True, slots=True)
class Save:
    ruleset_hash: str
    seed: str
    log: tuple[Entry, ...]


def save_obj(s: Save) -> dict:
    return {"ruleset_hash": s.ruleset_hash, "seed": s.seed, "log": [entry_obj(e) for e in s.log]}


def save_from_obj(raw: object) -> Save:
    r = Reader(raw, "save", LogError)
    ruleset_hash = _hex32(r.value("ruleset_hash"), "ruleset_hash")
    seed = _hex32(r.value("seed"), "seed")
    log = tuple(entry_from_obj(e) for e in r.list("log", 0, MAX_U32))
    r.done()
    return Save(ruleset_hash=ruleset_hash, seed=seed, log=log)


def load_save(config: Config, save: Save, dice: DiceSource, rounds: RoundAssigner = IndexRounds()) -> tuple[State, str]:
    """Check a save belongs to this ruleset, then replay it."""
    if save.ruleset_hash != config.ruleset_hash:
        raise LogError("the save was made with a different ruleset")
    return replay(config, bytes.fromhex(save.seed), save.log, dice, rounds)
