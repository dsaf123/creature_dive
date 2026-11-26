"""Text rendering. Pure functions from engine values to strings.

This is the only place display names appear: they come from the labels file.
"""

import json
from pathlib import Path

from engine.actions import (
    Bank, Catch, ChooseStarter, Enter, Exit, Search, StepDown, StepUp, Switch, UseMove,
)
from engine.battle import catch_chance
from engine.config import Config
from engine.state import (
    BATTLE_PHASES, Creature, State, attack, defense, fighters, location_of, max_hp, pool_max, speed,
)


class Labels:
    def __init__(self, raw: dict):
        self.raw = raw

    @classmethod
    def load(cls, path: Path) -> "Labels":
        return cls(json.loads(path.read_text()))

    def _get(self, group: str, key: int) -> str:
        return self.raw.get(group, {}).get(str(key), f"{group}#{key}")

    def species(self, i: int) -> str:
        return self._get("species", i)

    def move(self, i: int) -> str:
        return self._get("moves", i)

    def type(self, i: int) -> str:
        return self._get("types", i)

    def rarity(self, i: int) -> str:
        return self._get("rarity", i)

    def location(self, i: int) -> str:
        return self._get("locations", i)


def pct(ppm_value: int) -> str:
    """Format ppm as a percentage with one decimal, using integer math."""
    tenths = (ppm_value + 500) // 1000
    return f"{tenths // 10}.{tenths % 10}%"


def bar(hp: int, mh: int, width: int = 12) -> str:
    filled = (hp * width + mh - 1) // mh if hp else 0
    return "[" + "#" * filled + "." * (width - filled) + "]"


def creature_name(config: Config, labels: Labels, c: Creature) -> str:
    star = " *shiny*" if c.shiny else ""
    return f"{labels.species(c.species)} Lv{c.level}{star}"


def status_tags(c: Creature) -> str:
    tags = []
    if c.fainted:
        tags.append("FAINTED")
    if c.stunned:
        tags.append("stunned")
    if c.stun_guard:
        tags.append("stun-immune")
    if c.bleed:
        tags.append(f"bleeding {c.bleed}")
    return (" " + " ".join(tags)) if tags else ""


def creature_line(config: Config, labels: Labels, c: Creature) -> str:
    mh = max_hp(config, c)
    sp = config.species_by_id[c.species]
    return (
        f"{creature_name(config, labels, c):24} {labels.type(sp.type):7} "
        f"HP {c.hp:3}/{mh:<3} {bar(c.hp, mh)} charges {c.pool:2}/{pool_max(config, c):<2}"
        f"{status_tags(c)}"
    )


def move_summary(config: Config, labels: Labels, move_id: int) -> str:
    if move_id == config.battle.basic_strike.id:
        b = config.battle.basic_strike
        return f"{labels.move(move_id)} (power {b.power}, cost 0, typeless)"
    m = config.moves_by_id[move_id]
    extra = []
    if m.kind == "damage":
        extra.append(f"power {m.power}")
    if m.stun_chance_ppm:
        extra.append(f"stun {pct(m.stun_chance_ppm)}")
    if m.bleed_chance_ppm:
        extra.append(f"bleed {pct(m.bleed_chance_ppm)}")
    if m.kind in ("heal", "revive"):
        extra.append(f"{m.kind} {pct(m.heal_ppm)} of max HP")
    extra.append(f"acc {pct(m.accuracy_ppm)}")
    extra.append(f"cost {m.cost}")
    return f"{labels.move(move_id)} [{labels.type(m.type)}] ({', '.join(extra)})"


def describe_action(config: Config, labels: Labels, state: State, a) -> str:
    t = type(a)
    if t is ChooseStarter:
        sp = config.species_by_id[a.species_id]
        b = sp.base
        return (
            f"Choose {labels.species(a.species_id)} [{labels.type(sp.type)}] "
            f"(HP {b.hp}, ATK {b.atk}, DEF {b.def_}, SPD {b.spd})"
        )
    if t is Enter:
        loc = config.locations_by_id[a.location]
        return (
            f"Enter {labels.location(a.location)} (wild Lv{loc.base_level}+ at depth 0, "
            f"{pct(loc.encounter_chance_ppm)} encounters, changes down to depth {loc.useful_depth})"
        )
    if t is Search:
        return f"Search here at depth {state.depth}"
    if t is StepDown:
        return f"Step down to depth {state.depth + 1} (includes a search)"
    if t is StepUp:
        return f"Step up to depth {state.depth - 1} (includes a search)"
    if t is Bank:
        n = len(state.carry)
        return f"Bank: store {n} carried creature{'s' if n != 1 else ''} and restore the party"
    if t is Exit:
        return "Exit to town"
    if t is Catch:
        return f"Attempt a catch ({pct(catch_chance(config, state))})"
    if t is Switch:
        c = fighters(state)[a.slot]
        free = " (free)" if state.phase == "battle_forced_switch" else " (uses the turn)"
        return f"Switch to {creature_name(config, labels, c)}{free}"
    if t is UseMove:
        text = "Use " + move_summary(config, labels, a.move_id)
        if a.target is not None:
            text += f" on {creature_name(config, labels, fighters(state)[a.target])}"
        return text
    return a.NAME


def render(config: Config, labels: Labels, state: State, random_actions: int) -> str:
    lines = []
    if state.phase == "setup":
        lines.append("A new account. Choose your starter.")
        return "\n".join(lines)
    place = labels.location(state.location) if state.location is not None else ""
    depth_max = location_of(config, state).max_depth if state.location is not None else 0
    where = {
        "town": "In town",
        "dive_idle": f"Diving in {place}: depth {state.depth}/{depth_max}",
        "battle": f"Battle in {place} at depth {state.depth}, turn {state.battle.turn + 1 if state.battle else ''}",
        "battle_forced_switch": f"Battle in {place} at depth {state.depth}: your fighter fainted",
    }[state.phase]
    lines.append(f"== {where} | chain {state.chain} | banked {len(state.bank)} | timestamps used {random_actions} ==")
    if state.battle:
        w = state.battle.wild
        sp = config.species_by_id[w.species]
        lines.append(f"Wild ({labels.rarity(sp.rarity)}): {creature_line(config, labels, w)}")
        lines.append("")
    lines.append("Party:")
    for slot, c in enumerate(fighters(state)):
        marker = ">" if state.battle and slot == state.battle.active else " "
        lines.append(f" {marker}{slot + 1}. {creature_line(config, labels, c)}")
    carry = ", ".join(creature_name(config, labels, c) for c in state.carry) or "empty"
    lines.append(f"Carrying ({len(state.carry)}/{config.party.carry_slots}): {carry}")
    return "\n".join(lines)


def describe_change(config: Config, labels: Labels, before: State, after: State) -> list[str]:
    """Plain-language notes about what one action did, from the two states."""
    notes = []
    was_battle = before.phase in BATTLE_PHASES
    if not was_battle and after.phase == "battle":
        w = after.battle.wild
        sp = config.species_by_id[w.species]
        notes.append(f"A wild {creature_name(config, labels, w)} ({labels.rarity(sp.rarity)}) appears!")
        return notes
    if before.phase == "dive_idle" and after.phase == "dive_idle" and after.depth != before.depth:
        notes.append(f"You're now at depth {after.depth}. Nothing found.")
    elif before.phase == "dive_idle" and after == before:
        notes.append("Nothing found.")
    if not was_battle:
        return notes

    before_f = {c.id: c for c in before.bank}
    after_f = {c.id: c for c in after.bank}
    if after.battle is None:
        if len(after.carry) > len(before.carry):
            notes.append(f"Caught {creature_name(config, labels, after.carry[-1])}! Chain {after.chain}.")
        elif after.chain != before.chain + 1:  # a win adds 1 to the chain; a loss resets it
            lost = len(before.carry)
            notes.append(
                f"Your whole party fainted. {lost} carried creature{'s' if lost != 1 else ''} lost, "
                "chain reset. You come to at depth 0."
            )
        else:
            notes.append(f"Wild {labels.species(before.battle.wild.species)} fainted. You win! Chain {after.chain}.")
            for cid in after.party:
                b, a = before_f[cid], after_f[cid]
                if a.xp > b.xp:
                    msg = f"{labels.species(a.species)} gains {a.xp - b.xp} XP"
                    if a.level > b.level:
                        msg += f" and reaches level {a.level}"
                        learned = [labels.move(m) for m in a.known if m not in b.known]
                        if learned:
                            msg += f", learning {', '.join(learned)}"
                    notes.append(msg + ".")
        return notes

    bw, aw = before.battle.wild, after.battle.wild
    if aw.hp < bw.hp:
        notes.append(f"Wild {labels.species(aw.species)} takes {bw.hp - aw.hp} damage.")
    elif aw.hp > bw.hp:
        notes.append(f"Wild {labels.species(aw.species)} recovers {aw.hp - bw.hp} HP.")
    if aw.stunned and not bw.stunned:
        notes.append(f"Wild {labels.species(aw.species)} is stunned.")
    if aw.bleed > bw.bleed:
        notes.append(f"Wild {labels.species(aw.species)} is bleeding.")
    for cid in after.party:
        b, a = before_f[cid], after_f[cid]
        name = labels.species(a.species)
        if a.hp < b.hp:
            notes.append(f"{name} takes {b.hp - a.hp} damage." + (" It fainted!" if a.fainted else ""))
        elif a.hp > b.hp:
            notes.append(f"{name} " + ("is revived" if b.fainted else "recovers") + f" ({a.hp - b.hp} HP).")
        if a.stunned and not b.stunned:
            notes.append(f"{name} is stunned.")
        if a.bleed > b.bleed:
            notes.append(f"{name} is bleeding.")
    if not notes:
        notes.append("Nothing hit.")
    return notes


def stats_line(config: Config, labels: Labels, c: Creature) -> str:
    return (
        f"{creature_name(config, labels, c)}: ATK {attack(config, c)}, DEF {defense(config, c)}, "
        f"SPD {speed(config, c)}, XP {c.xp}"
    )
