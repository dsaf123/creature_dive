"""The ruleset config: schema, load-time validation and the ruleset hash.

Every tunable number lives here. The engine reads nothing else. Load a
config with `parse_config(text)` or `load_config(obj)`. Both validate
everything and raise ConfigError on the first problem.
"""

from dataclasses import dataclass, field
from types import MappingProxyType

from . import canonical
from .errors import ConfigError
from .intmath import PPM, U32
from .schema import Reader, to_obj

SPEC_VERSION = "0.1.0"

MOVE_KINDS = ("damage", "status", "heal", "revive")
ITEM_EFFECTS = ("heal", "revive", "charges", "cure")
AFTER_LOSS = ("depth0_restored", "town")

MAX_U32 = U32 - 1
MAX_MULT = 10 * PPM  # largest multiplier any ppm value may hold
MAX_ID = 1 << 16
MAX_LIST = 1 << 10

def _cache():
    """A load-time lookup field. It isn't part of the canonical form."""
    return field(default=None, init=False, repr=False, compare=False, metadata={"canonical": False})


@dataclass(frozen=True, slots=True)
class BaseStats:
    hp: int
    atk: int
    def_: int = field(metadata={"key": "def"})
    spd: int


@dataclass(frozen=True, slots=True)
class LearnEntry:
    level: int
    move: int


@dataclass(frozen=True, slots=True)
class Species:
    id: int
    type: int
    rarity: int
    base: BaseStats
    base_pool: int
    catcher: bool
    learnset: tuple[LearnEntry, ...]


@dataclass(frozen=True, slots=True)
class Move:
    id: int
    kind: str
    type: int
    power: int
    accuracy_ppm: int
    cost: int
    stun_chance_ppm: int
    bleed_chance_ppm: int
    heal_ppm: int


@dataclass(frozen=True, slots=True)
class BasicStrike:
    id: int
    power: int
    cost: int
    accuracy_ppm: int


@dataclass(frozen=True, slots=True)
class PartyRules:
    fighter_slots: int
    carry_slots: int
    prepared_moves: int


@dataclass(frozen=True, slots=True)
class Progression:
    level_cap: int
    stat_level_divisor: int
    pool_level_divisor: int
    xp_per_enemy_level: int
    xp_level_factor: int
    starter_level: int
    starter_species: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Trainers:
    """Trainer encounters in one location (optional; absent means none)."""

    min_depth: int  # trainers appear at this depth and below
    share_ppm: int  # the share of encounters there that are trainers
    team_size_weights: tuple[int, ...]  # entry i is the weight of a team of i + 1
    tier_weights: tuple[int, ...]  # one entry per rarity tier, for each team creature
    level_below_wild: int  # team level = the wild level there minus this
    xp_ppm: int  # XP multiplier for each team creature that faints
    item_chance_ppm: int  # the chance a win gives an item
    item_weights: tuple[int, ...]  # one entry per item kind, in config order


@dataclass(frozen=True, slots=True)
class Location:
    id: int
    max_depth: int
    useful_depth: int
    encounter_chance_ppm: int
    base_level: int
    depth_level_divisor: int
    weights_shallow: tuple[int, ...]
    weights_deep: tuple[int, ...]
    max_depth_bonus_tier: int
    max_depth_bonus_ppm: int
    species: tuple[int, ...]
    trainers: Trainers | None = None
    tiers: tuple = _cache()  # tier -> tuple of species ids, in location order. Set by Config.


@dataclass(frozen=True, slots=True)
class ChainRules:
    rarity_boost_per_step_ppm: int
    rarity_boost_max_ppm: int
    boosted_tiers: tuple[int, ...]
    shiny_base_ppm: int
    shiny_per_step_ppm: int
    shiny_max_ppm: int
    level_divisor: int


@dataclass(frozen=True, slots=True)
class CatchRules:
    base_ppm: tuple[int, ...]
    hp_bonus_ppm: int
    catcher_first_bonus_ppm: int
    catcher_max: int
    catcher_decay_divisor: int
    cap_ppm: int


@dataclass(frozen=True, slots=True)
class BattleRules:
    type_chart_ppm: tuple[tuple[int, ...], ...]
    same_type_bonus_ppm: int
    crit_chance_ppm: int
    crit_multiplier_ppm: int
    spread_min_ppm: int
    spread_max_ppm: int
    stun_immune_turns: int
    bleed_tick_ppm: int
    bleed_turns: int
    basic_strike: BasicStrike


@dataclass(frozen=True, slots=True)
class ItemKind:
    id: int
    effect: str  # one of ITEM_EFFECTS
    amount_ppm: int  # of max HP (heal, revive) or of the charge pool (charges); 0 for cure


@dataclass(frozen=True, slots=True)
class ItemRules:
    """Items (optional; absent means the ruleset has none)."""

    max_stack: int  # the most of one item you can hold
    kinds: tuple[ItemKind, ...]


@dataclass(frozen=True, slots=True)
class Config:
    party: PartyRules
    progression: Progression
    locations: tuple[Location, ...]
    chain: ChainRules
    catch: CatchRules
    battle: BattleRules
    after_loss: str
    species: tuple[Species, ...]
    moves: tuple[Move, ...]
    items: ItemRules | None = None
    # Lookup caches, built once at load time. Not part of the canonical form.
    species_by_id: MappingProxyType = _cache()
    moves_by_id: MappingProxyType = _cache()
    locations_by_id: MappingProxyType = _cache()
    items_by_id: MappingProxyType = _cache()
    ruleset_hash: str = _cache()

    def __post_init__(self) -> None:
        object.__setattr__(self, "species_by_id", MappingProxyType({s.id: s for s in self.species}))
        object.__setattr__(self, "moves_by_id", MappingProxyType({m.id: m for m in self.moves}))
        object.__setattr__(self, "locations_by_id", MappingProxyType({loc.id: loc for loc in self.locations}))
        kinds = self.items.kinds if self.items is not None else ()
        object.__setattr__(self, "items_by_id", MappingProxyType({k.id: k for k in kinds}))
        for loc in self.locations:
            by_tier = tuple(
                tuple(sid for sid in loc.species if self.species_by_id[sid].rarity == t)
                for t in range(self.tiers)
            )
            object.__setattr__(loc, "tiers", by_tier)
        object.__setattr__(self, "ruleset_hash", compute_ruleset_hash(to_obj(self)))

    @property
    def tiers(self) -> int:
        return len(self.catch.base_ppm)

    @property
    def types(self) -> int:
        return len(self.battle.type_chart_ppm)


def compute_ruleset_hash(config_obj: object) -> str:
    """ruleset_hash = SHA256(canonical({"spec_version": ..., "config": <config>}))."""
    return canonical.hash_obj({"spec_version": SPEC_VERSION, "config": config_obj})


# ---------------------------------------------------------------------------
# Parsing


def _base(r: Reader) -> BaseStats:
    b = BaseStats(
        hp=r.int("hp", 1, 10_000),
        atk=r.int("atk", 1, 10_000),
        def_=r.int("def", 1, 10_000),
        spd=r.int("spd", 1, 10_000),
    )
    r.done()
    return b


def _species(r: Reader) -> Species:
    learnset = []
    for e in r.objs("learnset", 0, MAX_LIST):
        learnset.append(LearnEntry(level=e.int("level", 1, MAX_U32), move=e.int("move", 0, MAX_ID)))
        e.done()
    s = Species(
        id=r.int("id", 0, MAX_ID),
        type=r.int("type", 0, MAX_ID),
        rarity=r.int("rarity", 0, MAX_ID),
        base=_base(r.obj("base")),
        base_pool=r.int("base_pool", 0, 10_000),
        catcher=r.bool("catcher"),
        learnset=tuple(learnset),
    )
    r.done()
    return s


def _move(r: Reader) -> Move:
    m = Move(
        id=r.int("id", 0, MAX_ID),
        kind=r.enum("kind", MOVE_KINDS),
        type=r.int("type", 0, MAX_ID),
        power=r.int("power", 0, 10_000),
        accuracy_ppm=r.int("accuracy_ppm", 0, PPM),
        cost=r.int("cost", 0, 10_000),
        stun_chance_ppm=r.int("stun_chance_ppm", 0, PPM),
        bleed_chance_ppm=r.int("bleed_chance_ppm", 0, PPM),
        heal_ppm=r.int("heal_ppm", 0, PPM),
    )
    r.done()
    return m


def _location(r: Reader) -> Location:
    loc = Location(
        id=r.int("id", 0, MAX_ID),
        max_depth=r.int("max_depth", 1, 1 << 16),
        useful_depth=r.int("useful_depth", 1, 1 << 16),
        encounter_chance_ppm=r.int("encounter_chance_ppm", 0, PPM),
        base_level=r.int("base_level", 1, 1000),
        depth_level_divisor=r.int("depth_level_divisor", 1, 1 << 16),
        weights_shallow=r.ints("weights_shallow", 0, PPM, 1, 16),
        weights_deep=r.ints("weights_deep", 0, PPM, 1, 16),
        max_depth_bonus_tier=r.int("max_depth_bonus_tier", 0, 15),
        max_depth_bonus_ppm=r.int("max_depth_bonus_ppm", 0, MAX_MULT),
        species=r.ints("species", 0, MAX_ID, 1, MAX_LIST),
        trainers=_trainers(r.obj("trainers")) if r.has("trainers") else None,
    )
    r.done()
    return loc


def _trainers(r: Reader) -> Trainers:
    t = Trainers(
        min_depth=r.int("min_depth", 0, 1 << 16),
        share_ppm=r.int("share_ppm", 0, PPM),
        team_size_weights=r.ints("team_size_weights", 0, PPM, 1, 16),
        tier_weights=r.ints("tier_weights", 0, PPM, 1, 16),
        level_below_wild=r.int("level_below_wild", 0, 1000),
        xp_ppm=r.int("xp_ppm", 0, MAX_MULT),
        item_chance_ppm=r.int("item_chance_ppm", 0, PPM),
        item_weights=r.ints("item_weights", 0, PPM, 0, MAX_LIST),
    )
    r.done()
    return t


def _items(r: Reader) -> ItemRules:
    kinds = []
    for k in r.objs("kinds", 1, MAX_LIST):
        kinds.append(ItemKind(
            id=k.int("id", 0, MAX_ID),
            effect=k.enum("effect", ITEM_EFFECTS),
            amount_ppm=k.int("amount_ppm", 0, PPM),
        ))
        k.done()
    rules = ItemRules(max_stack=r.int("max_stack", 1, 1000), kinds=tuple(kinds))
    r.done()
    return rules


def _read(raw: object) -> Config:
    top = Reader(raw, "config", ConfigError)

    p = top.obj("party")
    party = PartyRules(
        fighter_slots=p.int("fighter_slots", 1, 64),
        carry_slots=p.int("carry_slots", 1, 64),
        prepared_moves=p.int("prepared_moves", 1, 16),
    )
    p.done()

    g = top.obj("progression")
    progression = Progression(
        level_cap=g.int("level_cap", 1, 1000),
        stat_level_divisor=g.int("stat_level_divisor", 1, 1000),
        pool_level_divisor=g.int("pool_level_divisor", 1, 1000),
        xp_per_enemy_level=g.int("xp_per_enemy_level", 0, 10_000),
        xp_level_factor=g.int("xp_level_factor", 1, 10_000),
        starter_level=g.int("starter_level", 1, 1000),
        starter_species=g.ints("starter_species", 0, MAX_ID, 1, MAX_LIST),
    )
    g.done()

    locations = tuple(_location(r) for r in top.objs("locations", 1, 64))

    c = top.obj("chain")
    chain = ChainRules(
        rarity_boost_per_step_ppm=c.int("rarity_boost_per_step_ppm", 0, PPM),
        rarity_boost_max_ppm=c.int("rarity_boost_max_ppm", 0, MAX_MULT),
        boosted_tiers=c.ints("boosted_tiers", 0, 15, 0, 16),
        shiny_base_ppm=c.int("shiny_base_ppm", 0, PPM),
        shiny_per_step_ppm=c.int("shiny_per_step_ppm", 0, PPM),
        shiny_max_ppm=c.int("shiny_max_ppm", 0, PPM),
        level_divisor=c.int("level_divisor", 1, 1 << 16),
    )
    c.done()

    k = top.obj("catch")
    catch = CatchRules(
        base_ppm=k.ints("base_ppm", 0, PPM, 1, 16),
        hp_bonus_ppm=k.int("hp_bonus_ppm", 0, PPM),
        catcher_first_bonus_ppm=k.int("catcher_first_bonus_ppm", 0, PPM),
        catcher_max=k.int("catcher_max", 0, 64),
        catcher_decay_divisor=k.int("catcher_decay_divisor", 1, 1000),
        cap_ppm=k.int("cap_ppm", 0, PPM),
    )
    k.done()

    b = top.obj("battle")
    chart = []
    for i, row in enumerate(b.list("type_chart_ppm", 1, 64)):
        if type(row) is not list or not all(type(v) is int and 1 <= v <= MAX_MULT for v in row):
            raise ConfigError(f"config.battle.type_chart_ppm[{i}]: expected a list of multipliers")
        chart.append(tuple(row))
    bs = b.obj("basic_strike")
    basic = BasicStrike(
        id=bs.int("id", 0, MAX_ID),
        power=bs.int("power", 1, 10_000),
        cost=bs.int("cost", 0, 0),
        accuracy_ppm=bs.int("accuracy_ppm", 0, PPM),
    )
    bs.done()
    battle = BattleRules(
        type_chart_ppm=tuple(chart),
        same_type_bonus_ppm=b.int("same_type_bonus_ppm", 0, MAX_MULT),
        crit_chance_ppm=b.int("crit_chance_ppm", 0, PPM),
        crit_multiplier_ppm=b.int("crit_multiplier_ppm", 0, MAX_MULT),
        spread_min_ppm=b.int("spread_min_ppm", 0, MAX_MULT),
        spread_max_ppm=b.int("spread_max_ppm", 0, MAX_MULT),
        stun_immune_turns=b.int("stun_immune_turns", 0, 100),
        bleed_tick_ppm=b.int("bleed_tick_ppm", 0, PPM),
        bleed_turns=b.int("bleed_turns", 1, 100),
        basic_strike=basic,
    )
    b.done()

    after_loss = top.enum("after_loss", AFTER_LOSS)
    species = tuple(_species(r) for r in top.objs("species", 1, MAX_LIST))
    moves = tuple(_move(r) for r in top.objs("moves", 0, MAX_LIST))
    items = _items(top.obj("items")) if top.has("items") else None
    top.done()

    _validate(party, progression, locations, chain, catch, battle, species, moves, items)
    return Config(
        party=party,
        progression=progression,
        locations=locations,
        chain=chain,
        catch=catch,
        battle=battle,
        after_loss=after_loss,
        species=species,
        moves=moves,
        items=items,
    )


def _unique(ids, what: str) -> None:
    seen = set()
    for i in ids:
        if i in seen:
            raise ConfigError(f"duplicate {what}: {i}")
        seen.add(i)


def _validate(party, progression, locations, chain, catch, battle, species, moves, items) -> None:
    ntypes = len(battle.type_chart_ppm)
    for i, row in enumerate(battle.type_chart_ppm):
        if len(row) != ntypes:
            raise ConfigError(f"type chart row {i} has {len(row)} entries, expected {ntypes}")

    # catch.base_ppm has one entry per rarity tier, so it sets the tier count.
    tiers = len(catch.base_ppm)
    for t in chain.boosted_tiers:
        if t >= tiers:
            raise ConfigError(f"boosted tier {t} isn't a rarity tier")
    _unique(chain.boosted_tiers, "boosted tier")
    if battle.spread_min_ppm > battle.spread_max_ppm:
        raise ConfigError("spread_min_ppm is greater than spread_max_ppm")
    if progression.starter_level > progression.level_cap:
        raise ConfigError("starter_level is above level_cap")

    _unique([m.id for m in moves], "move id")
    move_ids = {m.id for m in moves}
    if battle.basic_strike.id in move_ids:
        raise ConfigError("the basic strike id is also a move id")
    for m in moves:
        where = f"move {m.id}"
        if m.type >= ntypes:
            raise ConfigError(f"{where}: type {m.type} doesn't exist")
        if m.kind == "damage":
            if m.power < 1 or m.heal_ppm != 0:
                raise ConfigError(f"{where}: a damage move needs power >= 1 and heal_ppm 0")
        elif m.kind == "status":
            if m.power != 0 or m.heal_ppm != 0:
                raise ConfigError(f"{where}: a status move needs power 0 and heal_ppm 0")
            if m.stun_chance_ppm == 0 and m.bleed_chance_ppm == 0:
                raise ConfigError(f"{where}: a status move needs a stun or bleed chance")
        else:  # heal or revive
            if m.power != 0 or m.stun_chance_ppm != 0 or m.bleed_chance_ppm != 0:
                raise ConfigError(f"{where}: a {m.kind} move needs power 0 and no status chances")
            if m.heal_ppm == 0:
                raise ConfigError(f"{where}: a {m.kind} move needs heal_ppm >= 1")

    _unique([s.id for s in species], "species id")
    species_by_id = {s.id: s for s in species}
    revive_ppms = [m.heal_ppm for m in moves if m.kind == "revive"]
    for s in species:
        where = f"species {s.id}"
        if s.type >= ntypes:
            raise ConfigError(f"{where}: type {s.type} doesn't exist")
        if s.rarity >= tiers:
            raise ConfigError(f"{where}: rarity {s.rarity} isn't a tier")
        prev_level = 0
        for e in s.learnset:
            if e.move not in move_ids:
                raise ConfigError(f"{where}: learnset move {e.move} doesn't exist")
            if e.level < prev_level:
                raise ConfigError(f"{where}: learnset levels must not decrease")
            if e.level > progression.level_cap:
                raise ConfigError(f"{where}: learnset level {e.level} is above level_cap")
            prev_level = e.level
        _unique([e.move for e in s.learnset], f"move in the learnset of {where}")
        # A revive must bring any creature back with at least 1 HP. max_hp is
        # never below the base HP, so checking the base is enough.
        for heal_ppm in revive_ppms:
            if s.base.hp * heal_ppm // PPM < 1:
                raise ConfigError(f"{where}: a revive would leave it at 0 HP")

    for sid in progression.starter_species:
        if sid not in species_by_id:
            raise ConfigError(f"starter species {sid} doesn't exist")
    _unique(progression.starter_species, "starter species")

    if items is not None:
        _validate_items(items, species)
    _unique([loc.id for loc in locations], "location id")
    for loc in locations:
        _validate_location(loc, tiers, progression, species_by_id)
        if loc.trainers is not None:
            _validate_trainers(loc, tiers, progression, species_by_id, items)


def _validate_items(items: ItemRules, species) -> None:
    _unique([k.id for k in items.kinds], "item id")
    for k in items.kinds:
        where = f"item {k.id}"
        if k.effect == "cure":
            if k.amount_ppm != 0:
                raise ConfigError(f"{where}: a cure needs amount_ppm 0")
        elif k.amount_ppm == 0:
            raise ConfigError(f"{where}: a {k.effect} item needs amount_ppm >= 1")
        if k.effect == "revive":
            # As for revive moves: any creature must come back with at least 1 HP.
            for s in species:
                if s.base.hp * k.amount_ppm // PPM < 1:
                    raise ConfigError(f"{where}: it would revive species {s.id} at 0 HP")


def _validate_trainers(loc: Location, tiers: int, progression: Progression, species_by_id: dict, items) -> None:
    where = f"location {loc.id} trainers"
    t = loc.trainers
    if t.min_depth > loc.max_depth:
        raise ConfigError(f"{where}: min_depth is deeper than max_depth")
    if sum(t.team_size_weights) == 0:
        raise ConfigError(f"{where}: every team size weight is 0")
    if len(t.tier_weights) != tiers:
        raise ConfigError(f"{where}: tier_weights needs one entry per rarity tier ({tiers})")
    if sum(t.tier_weights) == 0:
        raise ConfigError(f"{where}: every tier weight is 0")
    for tier, w in enumerate(t.tier_weights):
        if w and not any(species_by_id[sid].rarity == tier for sid in loc.species):
            raise ConfigError(f"{where}: rarity tier {tier} has a weight but no species")
    # The shallowest trainer has the lowest level: depth min_depth, chain 0.
    lowest = min(loc.base_level + min(t.min_depth, loc.useful_depth) // loc.depth_level_divisor, progression.level_cap)
    if lowest - t.level_below_wild < 1:
        raise ConfigError(f"{where}: level_below_wild would make a team creature level 0 or lower")
    nkinds = len(items.kinds) if items is not None else 0
    if len(t.item_weights) != nkinds:
        raise ConfigError(f"{where}: item_weights needs one entry per item kind ({nkinds})")
    if t.item_chance_ppm and sum(t.item_weights) == 0:
        raise ConfigError(f"{where}: item_chance_ppm is above 0 but every item weight is 0")


def _validate_location(loc: Location, tiers: int, progression: Progression, species_by_id: dict) -> None:
    where = f"location {loc.id}"
    if len(loc.weights_shallow) != tiers or len(loc.weights_deep) != tiers:
        raise ConfigError(f"{where}: weights_shallow and weights_deep need one entry per rarity tier ({tiers})")
    if sum(loc.weights_shallow) == 0 or sum(loc.weights_deep) == 0:
        raise ConfigError(f"{where}: every rarity weight is 0 at depth 0 or at useful_depth")
    if loc.max_depth_bonus_tier >= tiers:
        raise ConfigError(f"{where}: max_depth_bonus_tier isn't a rarity tier")
    if loc.useful_depth > loc.max_depth:
        raise ConfigError(f"{where}: useful_depth is deeper than max_depth")
    if loc.base_level > progression.level_cap:
        raise ConfigError(f"{where}: base_level is above level_cap")
    for sid in loc.species:
        if sid not in species_by_id:
            raise ConfigError(f"{where}: species {sid} doesn't exist")
    _unique(loc.species, f"species in {where}")
    for t in range(tiers):
        if loc.weights_shallow[t] == 0 and loc.weights_deep[t] == 0:
            continue
        if not any(species_by_id[sid].rarity == t for sid in loc.species):
            raise ConfigError(f"{where}: rarity tier {t} has a weight but no species")


def load_config(raw: object) -> Config:
    """Build and validate a Config from a parsed JSON object."""
    return _read(raw)


def parse_config(text: str) -> Config:
    """Parse JSON text strictly, then build and validate a Config."""
    try:
        raw = canonical.parse(text)
    except ConfigError:
        raise
    except Exception as e:
        raise ConfigError(str(e)) from None
    return _read(raw)
