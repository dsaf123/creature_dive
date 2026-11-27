"""The assist tools beside the game: a depth map with the odds, a battle
calculator, the dex, a trainer card and the proof panel.

Every number comes from the engine's own functions, because everything
here is public: the design doc says clients can show anything derivable
(odds, encounter tables, chain math). Nothing here predicts a roll, since
the dice for the next action don't exist yet.
"""

from dataclasses import dataclass, field

from cli.render import Labels, pct
from engine import canonical
from engine.actions import action_obj
from engine.battle import catch_chance, damage, player_moves, wild_moves
from engine.config import Config, Move
from engine.dice import IndexRounds, MockDice
from engine.errors import EngineError
from engine.encounter import encounter_level, rarity_weights, shiny_ppm
from engine.intmath import PPM
from engine.log import append, entry_hash, genesis_hash, load_save, save_from_obj
from engine.state import BATTLE_PHASES, Creature, State, fighters, initial_state, max_hp, speed, state_hash


# ---------------------------------------------------------------------------
# History: totals derived from the log, the way a replay would see them


@dataclass
class History:
    seen: set = field(default_factory=set)
    battles: int = 0
    wins: int = 0
    catches: int = 0
    losses: int = 0
    shinies_seen: int = 0
    deepest: int = 0
    deepest_at: dict = field(default_factory=dict)  # location id -> deepest depth reached there
    best_chain: int = 0
    new_wild: bool = False  # the current battle's wild species had never been seen before it

    def observe(self, before: State, after: State) -> None:
        if after.battle is not None and before.battle is None:
            self.new_wild = after.battle.wild.species not in self.seen
            self.seen.add(after.battle.wild.species)
            self.shinies_seen += after.battle.wild.shiny
        if before.battle is not None and after.battle is None:
            self.battles += 1
            if len(after.carry) > len(before.carry):
                self.catches += 1
            elif after.chain == before.chain + 1:
                self.wins += 1
            else:
                self.losses += 1
        self.deepest = max(self.deepest, after.depth)
        if after.location is not None:
            self.deepest_at[after.location] = max(self.deepest_at.get(after.location, 0), after.depth)
        self.best_chain = max(self.best_chain, after.chain)

    @classmethod
    def from_log(cls, config: Config, seed: bytes, log, dice=None, rounds=None) -> "History":
        h = cls()
        state, head = initial_state(), genesis_hash(config.ruleset_hash, seed)
        dice = dice or MockDice()
        rounds = rounds or IndexRounds()
        for i, entry in enumerate(log):
            played = append(config, seed, state, head, i, entry.action, dice, rounds)
            h.observe(state, played.state)
            state, head = played.state, played.head
        return h


# ---------------------------------------------------------------------------
# The map: what a search finds at each depth


def owned_species(state: State) -> set:
    """Species you own: banked or carried, the dex's "owned"."""
    return {c.species for c in state.bank} | {c.species for c in state.carry}


def new_find_ppm(loc, depth: int, shares: list[int], owned: set) -> int:
    """The chance an encounter at this depth is a wild species you don't own, in ppm.

    Within a tier every species is equally likely, so a tier with k of its n
    species missing gives shares[t] * k // n. From the trainers' min_depth
    down, a trainer takes share_ppm of encounters, and those can't be caught.
    """
    total = 0
    for t, pool in enumerate(loc.tiers):
        missing = sum(1 for sp in pool if sp not in owned)
        if pool and missing:
            total += shares[t] * missing // len(pool)
    tr = loc.trainers
    if tr is not None and depth >= tr.min_depth:
        total = total * (PPM - tr.share_ppm) // PPM
    return total


def location_map(config: Config, labels: Labels, state: State, history: History, loc) -> dict:
    """One location's cross-section: wild level and rarity mix at every depth, at the current chain.

    Deeper than useful_depth nothing changes until max_depth, where one tier
    gets its bonus, so the rows are 0..useful_depth and then max_depth. The
    chain is the one you have now; entering another location starts it at 0.
    """
    from .view import depth_band

    chain = state.chain if state.location == loc.id else 0
    depths = list(range(loc.useful_depth + 1))
    if loc.max_depth > loc.useful_depth:
        depths.append(loc.max_depth)
    owned = owned_species(state)
    rows = []
    for d in depths:
        weights = rarity_weights(config, loc, d, chain)
        total = sum(weights)
        shares = [w * PPM // total if total else 0 for w in weights]
        new = new_find_ppm(loc, d, shares, owned)
        rows.append({
            "depth": d,
            "level": encounter_level(config, loc, d, chain),
            "band": depth_band(d),
            "tiers": [{"ppm": x, "pct": pct(x)} for x in shares],
            "new_ppm": new,
            "new": pct(new),
        })
    species = list(dict.fromkeys(loc.species))
    missing = [
        {"tier": t, "name": labels.rarity(t), "count": sum(1 for sp in pool if sp not in owned)}
        for t, pool in enumerate(loc.tiers)
    ]
    return {
        "id": loc.id,
        "name": labels.location(loc.id),
        "rows": rows,
        "base_level": loc.base_level,
        "useful_depth": loc.useful_depth,
        "max_depth": loc.max_depth,
        "chain": chain,
        "encounter": pct(loc.encounter_chance_ppm),
        "deepest": history.deepest_at.get(loc.id, 0),
        "fit_depth": fit_depth(rows, state),
        "found": sum(1 for sp in species if sp in owned),
        "total": len(species),
        "missing": [m for m in missing if m["count"]],
        "new_from": next((r["depth"] for r in rows if r["new_ppm"]), None),
        "tiers": [{"tier": t, "name": labels.rarity(t), "species": list(pool)} for t, pool in enumerate(loc.tiers)],
    }


def fit_depth(rows: list[dict], state: State) -> int | None:
    """The deepest depth whose wild level is at or below your best fighter's level.

    A reading aid built from public numbers, not a rule. None when even
    depth 0 is above your best fighter, or when you have no party yet. When
    the useful depth fits, everything below it fits too (the level stops
    rising there), so the answer is the bottom.
    """
    if not state.party:
        return None
    best = max(c.level for c in fighters(state))
    fits = [r["depth"] for r in rows if r["level"] <= best]
    return max(fits) if fits else None


def depth_map(config: Config, labels: Labels, state: State, history: History) -> dict:
    """Every location's map, plus where you are and the chain math they share."""
    shiny = shiny_ppm(config, state.chain)
    step = config.chain.level_divisor
    return {
        "locations": [location_map(config, labels, state, history, loc) for loc in config.locations],
        "current": state.location,
        "here": state.depth if state.location is not None else None,
        "best_level": max((c.level for c in fighters(state)), default=None),
        "chain": state.chain,
        "next_level_at_chain": (state.chain // step + 1) * step,
        "shiny": pct(shiny),
        "shiny_one_in": PPM // shiny if shiny else None,
        "fresh_shiny_one_in": PPM // shiny_ppm(config, 0) if shiny_ppm(config, 0) else None,
    }


# ---------------------------------------------------------------------------
# Battle calculator


class _FixedRoller:
    """A stand-in roller with chosen results, to compute damage bounds."""

    def __init__(self, crit: bool, spread_max: bool):
        self.crit, self.spread_max = crit, spread_max

    def roll(self, label: str, n: int) -> int:
        if label.endswith("crit"):
            return 0 if self.crit else n - 1
        if label.endswith("spread"):
            return n - 1 if self.spread_max else 0
        raise ValueError(label)

    def chance(self, label: str, ppm_value: int) -> bool:
        return self.roll(label, PPM) < ppm_value


def _move(config: Config, move_id: int):
    return config.battle.basic_strike if move_id == config.battle.basic_strike.id else config.moves_by_id[move_id]


def move_calc(config: Config, labels: Labels, attacker: Creature, defender: Creature, move_id: int) -> dict:
    m = _move(config, move_id)
    kind = m.kind if type(m) is Move else "basic"
    out = {
        "id": move_id,
        "name": labels.move(move_id),
        "kind": kind,
        "type": m.type if type(m) is Move else None,
        "cost": m.cost,
        "affordable": m.cost <= attacker.pool,
        "accuracy": pct(m.accuracy_ppm),
    }
    if kind in ("damage", "basic"):
        lo = damage(config, attacker, defender, m, _FixedRoller(crit=False, spread_max=False), "")
        hi = damage(config, attacker, defender, m, _FixedRoller(crit=False, spread_max=True), "")
        crit = damage(config, attacker, defender, m, _FixedRoller(crit=True, spread_max=True), "")
        mh = max_hp(config, defender)
        out.update(min=lo, max=hi, crit=crit, min_pct=lo * 100 // mh, max_pct=hi * 100 // mh, ko=lo >= defender.hp, ko_possible=crit >= defender.hp)
        if type(m) is Move:
            mult = config.battle.type_chart_ppm[m.type][config.species_by_id[defender.species].type]
            out["effect"] = {2 * PPM: "2x", PPM: "1x", PPM // 2: "1/2x"}.get(mult, pct(mult))
    if type(m) is Move:
        if m.stun_chance_ppm:
            out["stun"] = pct(m.stun_chance_ppm)
        if m.bleed_chance_ppm:
            out["bleed"] = pct(m.bleed_chance_ppm)
        if kind in ("heal", "revive"):
            out["heal"] = pct(m.heal_ppm)
    return out


def battle_calc(config: Config, labels: Labels, state: State) -> dict | None:
    if state.phase not in BATTLE_PHASES:
        return None
    b = state.battle
    me, wild = fighters(state)[b.active], b.wild
    if me.fainted:
        return {"active_fainted": True}
    my_spd, wild_spd = speed(config, me), speed(config, wild)
    usable = {a.move_id for a in player_moves(config, state)} if state.phase == "battle" else set()
    yours = [move_calc(config, labels, me, wild, m) for m in dict.fromkeys(me.prepared)]
    yours.append(move_calc(config, labels, me, wild, config.battle.basic_strike.id))
    for m in yours:
        m["usable"] = m["id"] in usable
    return {
        "active_fainted": False,
        "you_first": my_spd >= wild_spd,
        "speed": [my_spd, wild_spd],
        "yours": yours,
        "theirs": [move_calc(config, labels, wild, me, m) for m in wild_moves(config, wild)]
        or [move_calc(config, labels, wild, me, config.battle.basic_strike.id)],
        "catch": pct(catch_chance(config, state)) if not b.trainer and len(state.carry) < config.party.carry_slots else None,
        "wild_hp": [wild.hp, max_hp(config, wild)],
        "your_hp": [me.hp, max_hp(config, me)],
    }


# ---------------------------------------------------------------------------
# Dex and trainer card


def wild_dex_status(state: State, history: History) -> str | None:
    """How the wild creature in this battle stands in your dex.

    "caught" if you own one of its species (banked or carried, the dex's
    "owned"), else "new" if this battle is the first time you've seen it,
    else "seen". None outside a battle.
    """
    if state.battle is None:
        return None
    species = state.battle.wild.species
    if any(c.species == species for c in state.bank + state.carry):
        return "caught"
    return "new" if history.new_wild else "seen"


def dex(config: Config, labels: Labels, state: State, history: History) -> list[dict]:
    owned = owned_species(state)
    out = []
    for sp in config.species:
        status = "owned" if sp.id in owned else "seen" if sp.id in history.seen else "unknown"
        out.append({
            "id": sp.id,
            "name": labels.species(sp.id),
            "status": status,
            "type": sp.type,
            "type_name": labels.type(sp.type),
            "rarity": sp.rarity,
            "rarity_name": labels.rarity(sp.rarity),
            "catcher": sp.catcher,
            "base": {"hp": sp.base.hp, "atk": sp.base.atk, "def": sp.base.def_, "spd": sp.base.spd},
            "learnset": [{"level": e.level, "move": labels.move(e.move)} for e in sp.learnset],
            "sprite": f"assets/species/{sp.id}.png",
        })
    return out


def trainer(state: State, history: History, random_actions: int) -> dict:
    return {
        "banked": len(state.bank),
        "species_owned": len({c.species for c in state.bank}),
        "shinies_owned": sum(c.shiny for c in state.bank),
        "battles": history.battles,
        "wins": history.wins,
        "catches": history.catches,
        "losses": history.losses,
        "shinies_seen": history.shinies_seen,
        "deepest": history.deepest,
        "best_chain": history.best_chain,
        "timestamps": random_actions,
    }


# ---------------------------------------------------------------------------
# Proof: the save is a log anyone can replay


def _short_action(entry) -> str:
    obj = action_obj(entry.action)
    name = obj.pop("type")
    args = ",".join(f"{k}={v}" for k, v in sorted(obj.items()))
    return f"{name}({args})"


def proof(config: Config, session, recent: int = 30) -> dict:
    log = session.log
    start = max(0, len(log) - recent)
    return {
        "ruleset": config.ruleset_hash,
        "seed": session.seed.hex(),
        "head": session.head,
        "state_hash": state_hash(session.state),
        "log_len": len(log),
        "random_actions": session.random_actions,
        "recent": [
            {"index": e.index, "action": _short_action(e), "dice_round": e.dice_round, "hash": entry_hash(e)}
            for e in reversed(log[start:])
        ],
    }


def _gloss(labels: Labels, action: dict) -> str:
    """A readable gloss of one raw action object. Display only; ids pass through."""
    kind = action.get("type")
    if kind == "choose_starter":
        return f"Choose {labels.species(action['species_id'])} as the starter"
    if kind == "set_party":
        return "Set the party to creatures " + ", ".join(f"#{i}" for i in action["creature_ids"])
    if kind == "prepare_moves":
        moves = ", ".join(labels.move(m) for m in action["move_ids"]) or "no moves"
        return f"Prepare {moves} on creature #{action['creature_id']}"
    if kind == "enter":
        return f"Enter {labels.location(action['location'])}"
    if kind == "use_move":
        target = f" on fighter {action['target']}" if "target" in action else ""
        return f"Use {labels.move(action['move_id'])}{target}"
    if kind == "switch":
        return f"Switch to fighter {action['slot']}"
    simple = {"step_down": "Step down", "step_up": "Step up", "search": "Search", "bank": "Bank",
              "exit": "Exit to town", "catch": "Throw a catch"}
    return simple.get(kind, str(kind))


def save_log(labels: Labels, session, before: int | None = None, count: int = 25) -> dict:
    """A page of the save file's log entries, read from disk, newest first.

    Each entry is shown as its canonical JSON: the exact bytes its SHA-256
    covers. An entry's hash is the next entry's prev_hash, and the last
    entry's hash is the log head. The first entry links to the genesis hash
    of the ruleset and seed. Display only: the Proof tab's replay is the check.
    """
    raw = canonical.parse(session.path.read_text())
    if type(raw) is not dict or type(raw.get("log")) is not list:
        raise EngineError("the save file has no log")
    log = raw["log"]
    total = len(log)
    end = total if before is None else before
    if type(end) is not int or not 0 <= end <= total:
        raise EngineError(f"before must be between 0 and {total}")
    if type(count) is not int or not 1 <= count <= 200:
        raise EngineError("count must be between 1 and 200")
    start = max(0, end - count)
    try:
        genesis = genesis_hash(raw.get("ruleset_hash"), bytes.fromhex(raw.get("seed")))
    except (TypeError, ValueError, EngineError):
        genesis = ""
    prev = genesis if start == 0 else canonical.hash_obj(log[start - 1])
    rows = []
    for i in range(start, end):
        e = log[i]
        text = canonical.encode(e)
        h = canonical.sha256_hex(text)
        action = e.get("action") if type(e) is dict else None
        try:
            gloss = _gloss(labels, action) if type(action) is dict else ""
        except (KeyError, TypeError):
            gloss = "(not a valid action)"
        rows.append({
            "index": i,
            "json": text.decode(),
            "hash": h,
            "links": type(e) is dict and e.get("prev_hash") == prev,
            "dice_round": e.get("dice_round") if type(e) is dict else None,
            "gloss": gloss,
        })
        prev = h
    rows.reverse()
    return {
        "file": session.path.name,
        "ruleset_hash": raw.get("ruleset_hash"),
        "seed": raw.get("seed"),
        "genesis": genesis,
        "head": canonical.hash_obj(log[-1]) if log else genesis,
        "total": total,
        "start": start,
        "end": end,
        "entries": rows,
    }


def verify(config: Config, session) -> dict:
    """Replay the save file from disk, from the first action, and compare."""
    stamps = None
    try:
        save = save_from_obj(canonical.parse(session.path.read_text()))
        if session.public:
            data = session.public.load_stamps(session.path)
            data["stamps"] = [x for x in data["stamps"] if x["index"] < len(save.log)]
            state, head = load_save(config, save, session.dice, session.public.rounds(data))
            problems = session.public.check(data, save.log, genesis_hash(config.ruleset_hash, bytes.fromhex(save.seed)))
            if problems:
                raise EngineError("the timestamps don't check out: " + "; ".join(problems[:3]))
            stamps = len(data["stamps"]) + 1
        else:
            state, head = load_save(config, save, MockDice())
    except (EngineError, OSError) as e:
        return {"ok": False, "error": f"the save doesn't replay: {e}", "replayed": 0, "head": "", "state_hash": ""}
    ok = head == session.head and state_hash(state) == state_hash(session.state)
    return {"ok": ok, "replayed": len(save.log), "head": head, "state_hash": state_hash(state), "stamps": stamps}


def type_chart(config: Config, labels: Labels) -> dict:
    chart = config.battle.type_chart_ppm
    return {"names": [labels.type(t) for t in range(len(chart))], "chart": [[pct(v) for v in row] for row in chart],
            "ppm": [list(row) for row in chart]}

