"""The game state, and the creature formulas that depend only on config.

A State is frozen. Constructing one checks that every stored integer is in
[0, 2^32) and that the phase and the battle agree, so a state that breaks
those rules can't exist.
"""

from dataclasses import dataclass, replace

from . import canonical
from .config import Config, Location, Species
from .errors import EngineError, InvalidAction
from .intmath import add, div, mul, u32
from .schema import to_obj

PHASES = ("setup", "town", "dive_idle", "battle", "battle_forced_switch")
BATTLE_PHASES = ("battle", "battle_forced_switch")
DIVE_PHASES = ("dive_idle",) + BATTLE_PHASES  # the phases spent inside a location


def _ints(values: tuple, what: str) -> None:
    if type(values) is not tuple:
        raise EngineError(f"{what} must be a tuple")
    for v in values:
        u32(v)


def _bool(v: object, what: str) -> None:
    if type(v) is not bool:
        raise EngineError(f"{what} must be a bool")


@dataclass(frozen=True, slots=True)
class Creature:
    id: int
    species: int
    level: int
    xp: int
    hp: int
    pool: int
    known: tuple[int, ...]
    prepared: tuple[int, ...]
    shiny: bool
    stunned: bool  # will skip its next action
    stun_guard: int  # turn ends left during which it can't be stunned
    bleed: int  # bleed turns left

    def __post_init__(self) -> None:
        for name in ("id", "species", "level", "xp", "hp", "pool", "stun_guard", "bleed"):
            u32(getattr(self, name))
        _ints(self.known, "known")
        _ints(self.prepared, "prepared")
        _bool(self.shiny, "shiny")
        _bool(self.stunned, "stunned")

    @property
    def fainted(self) -> bool:
        return self.hp == 0


@dataclass(frozen=True, slots=True)
class Battle:
    wild: Creature  # the opposing creature now in battle (a trainer's, in a trainer battle)
    active: int  # party slot of the player's active fighter
    turn: int  # battle turns resolved so far
    # A trainer battle's creatures still to come out, in order. None in a wild
    # battle; an empty tuple once a trainer's last creature is out.
    bench: tuple[Creature, ...] | None = None

    def __post_init__(self) -> None:
        if type(self.wild) is not Creature:
            raise EngineError("battle.wild must be a Creature")
        u32(self.active)
        u32(self.turn)
        if self.bench is not None and (
            type(self.bench) is not tuple or any(type(c) is not Creature for c in self.bench)
        ):
            raise EngineError("battle.bench must be a tuple of Creature")

    @property
    def trainer(self) -> bool:
        return self.bench is not None


@dataclass(frozen=True, slots=True)
class ItemCount:
    item: int  # an item kind id
    count: int  # at least 1

    def __post_init__(self) -> None:
        u32(self.item)
        u32(self.count)
        if self.count == 0:
            raise EngineError("an item count must be at least 1")


@dataclass(frozen=True, slots=True)
class State:
    phase: str
    next_id: int
    bank: tuple[Creature, ...]  # the collection, sorted by id
    party: tuple[int, ...]  # creature ids; a fighter slot is an index here
    carry: tuple[Creature, ...]  # caught this dive, not yet banked
    depth: int
    chain: int
    location: int | None = None  # the location id; present exactly in the dive phases
    battle: Battle | None = None
    # The items you hold, sorted by item id. None when you hold none, so a
    # state without items has the same canonical form as before items existed.
    items: tuple[ItemCount, ...] | None = None

    def __post_init__(self) -> None:
        if self.phase not in PHASES:
            raise EngineError(f"unknown phase {self.phase!r}")
        for name in ("next_id", "depth", "chain"):
            u32(getattr(self, name))
        _ints(self.party, "party")
        for group in (self.bank, self.carry):
            if type(group) is not tuple or any(type(c) is not Creature for c in group):
                raise EngineError("bank and carry must be tuples of Creature")
        if (self.battle is not None) != (self.phase in BATTLE_PHASES):
            raise EngineError("a battle must exist exactly in the battle phases")
        if (self.location is not None) != (self.phase in DIVE_PHASES):
            raise EngineError("a location must be set exactly while diving")
        if self.location is not None:
            u32(self.location)
        if self.items is not None:
            if type(self.items) is not tuple or not self.items or any(type(i) is not ItemCount for i in self.items):
                raise EngineError("items must be None or a non-empty tuple of ItemCount")
            ids = [i.item for i in self.items]
            if ids != sorted(set(ids)):
                raise EngineError("items must be sorted by id with no repeats")


def initial_state() -> State:
    return State(phase="setup", next_id=0, bank=(), party=(), carry=(), depth=0, chain=0)


def location_of(config: Config, state: State) -> Location:
    """The location the player is diving in."""
    if state.location is None:
        raise InvalidAction(f"not in a location in phase {state.phase}")
    loc = config.locations_by_id.get(state.location)
    if loc is None:
        raise EngineError(f"location {state.location} isn't in the config")
    return loc


def state_obj(state: State) -> object:
    return to_obj(state)


def state_hash(state: State) -> str:
    return canonical.hash_obj(to_obj(state))


# ---------------------------------------------------------------------------
# Creature formulas


def stat(config: Config, base: int, level: int) -> int:
    """stat(level) = base + base * level // stat_level_divisor."""
    return add(base, div(mul(base, level), config.progression.stat_level_divisor))


def species_of(config: Config, c: Creature) -> Species:
    return config.species_by_id[c.species]


def max_hp(config: Config, c: Creature) -> int:
    return stat(config, species_of(config, c).base.hp, c.level)


def attack(config: Config, c: Creature) -> int:
    return stat(config, species_of(config, c).base.atk, c.level)


def defense(config: Config, c: Creature) -> int:
    return stat(config, species_of(config, c).base.def_, c.level)


def speed(config: Config, c: Creature) -> int:
    return stat(config, species_of(config, c).base.spd, c.level)


def pool_max_at(config: Config, species: Species, level: int) -> int:
    """pool_max = base_pool + level // pool_level_divisor."""
    return add(species.base_pool, div(level, config.progression.pool_level_divisor))


def pool_max(config: Config, c: Creature) -> int:
    return pool_max_at(config, species_of(config, c), c.level)


def xp_for_level(config: Config, level: int) -> int:
    """Total XP needed to reach a level: level * level * xp_level_factor."""
    return mul(mul(level, level), config.progression.xp_level_factor)


def learned_moves(species: Species, level: int) -> tuple[int, ...]:
    """Every move learned at or below a level, in learnset order."""
    return tuple(e.move for e in species.learnset if e.level <= level)


def new_creature(config: Config, cid: int, species_id: int, level: int, shiny: bool) -> Creature:
    """A fresh creature: full HP and charges, the newest moves prepared."""
    species = config.species_by_id[species_id]
    known = learned_moves(species, level)
    n = config.party.prepared_moves
    c = Creature(
        id=cid,
        species=species_id,
        level=level,
        xp=xp_for_level(config, level),
        hp=1,
        pool=0,
        known=known,
        prepared=known[-n:] if len(known) > n else known,
        shiny=shiny,
        stunned=False,
        stun_guard=0,
        bleed=0,
    )
    return restored(config, c)


def clear_status(c: Creature) -> Creature:
    return replace(c, stunned=False, stun_guard=0, bleed=0)


def restored(config: Config, c: Creature) -> Creature:
    """Full HP and charges, revived, statuses cleared."""
    return replace(c, hp=max_hp(config, c), pool=pool_max(config, c), stunned=False, stun_guard=0, bleed=0)


# ---------------------------------------------------------------------------
# Looking up and replacing creatures


def bank_index(state: State, cid: int) -> int:
    for i, c in enumerate(state.bank):
        if c.id == cid:
            return i
    raise InvalidAction(f"creature {cid} isn't banked")


def banked(state: State, cid: int) -> Creature:
    return state.bank[bank_index(state, cid)]


def fighter(state: State, slot: int) -> Creature:
    if not 0 <= slot < len(state.party):
        raise InvalidAction(f"fighter slot {slot} doesn't exist")
    return banked(state, state.party[slot])


def fighters(state: State) -> tuple[Creature, ...]:
    return tuple(banked(state, cid) for cid in state.party)


def with_creature(state: State, c: Creature) -> State:
    """Replace the banked creature with the same id."""
    i = bank_index(state, c.id)
    return replace(state, bank=state.bank[:i] + (c,) + state.bank[i + 1 :])


def item_count(state: State, item_id: int) -> int:
    for i in state.items or ():
        if i.item == item_id:
            return i.count
    return 0


def with_item_count(state: State, item_id: int, count: int) -> State:
    """Set how many of one item you hold. A count of 0 removes the entry."""
    rest = [i for i in state.items or () if i.item != item_id]
    if count:
        rest.append(ItemCount(item_id, count))
    rest.sort(key=lambda i: i.item)
    return replace(state, items=tuple(rest) or None)


def with_party(state: State, fn) -> State:
    """Apply fn to every party fighter."""
    party = set(state.party)
    bank = tuple(fn(c) if c.id in party else c for c in state.bank)
    return replace(state, bank=bank)
