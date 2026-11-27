"""The JSON view the handheld front end draws from.

Pure functions from engine values (plus labels) to plain dicts. Like the
text client, this is presentation: names come from the labels file, and the
engine never sees any of it.
"""

from cli.render import Labels, describe_action, item_effect, move_summary, pct
from engine.actions import Bank, Catch, ChooseStarter, Enter, Exit, Search, StepDown, StepUp, Switch, UseItem, UseMove
from engine.battle import catch_chance
from engine.config import Config
from engine.legal import legal_actions
from engine.rules import is_random
from engine.state import Creature, State, attack, defense, fighters, max_hp, pool_max, speed, xp_for_level

DEPTH_BANDS = (0, 1, 4, 8, 16, 32)


def depth_band(depth: int) -> int:
    return max(i for i, d in enumerate(DEPTH_BANDS) if depth >= d)


def move_view(config: Config, labels: Labels, move_id: int) -> dict:
    if move_id == config.battle.basic_strike.id:
        b = config.battle.basic_strike
        return {"id": move_id, "name": labels.move(move_id), "kind": "basic", "type": None, "power": b.power, "cost": b.cost,
                "accuracy": pct(b.accuracy_ppm), "summary": move_summary(config, labels, move_id)}
    m = config.moves_by_id[move_id]
    return {"id": move_id, "name": labels.move(move_id), "kind": m.kind, "type": m.type, "type_name": labels.type(m.type),
            "power": m.power, "cost": m.cost, "accuracy": pct(m.accuracy_ppm), "summary": move_summary(config, labels, move_id)}


def creature_view(config: Config, labels: Labels, c: Creature) -> dict:
    sp = config.species_by_id[c.species]
    return {
        "id": c.id,
        "species": c.species,
        "name": labels.species(c.species),
        "type": sp.type,
        "type_name": labels.type(sp.type),
        "rarity": sp.rarity,
        "rarity_name": labels.rarity(sp.rarity),
        "catcher": sp.catcher,
        "level": c.level,
        "xp": c.xp,
        "xp_this_level": xp_for_level(config, c.level),
        "xp_next_level": xp_for_level(config, c.level + 1) if c.level < config.progression.level_cap else None,
        "hp": c.hp,
        "max_hp": max_hp(config, c),
        "pool": c.pool,
        "pool_max": pool_max(config, c),
        "atk": attack(config, c),
        "def": defense(config, c),
        "spd": speed(config, c),
        "shiny": c.shiny,
        "stunned": c.stunned,
        "stun_guard": c.stun_guard,
        "bleed": c.bleed,
        "fainted": c.fainted,
        "known": [move_view(config, labels, m) for m in c.known],
        "prepared": list(c.prepared),
        "sprite": f"assets/species/{c.species}{'_shiny' if c.shiny else ''}.png",
    }


def species_view(config: Config, labels: Labels, species_id: int) -> dict:
    sp = config.species_by_id[species_id]
    return {
        "id": sp.id, "name": labels.species(sp.id), "type": sp.type, "type_name": labels.type(sp.type),
        "rarity": sp.rarity, "rarity_name": labels.rarity(sp.rarity), "catcher": sp.catcher,
        "hp": sp.base.hp, "atk": sp.base.atk, "def": sp.base.def_, "spd": sp.base.spd,
        "sprite": f"assets/species/{sp.id}.png",
    }


def item_view(config: Config, labels: Labels, item_id: int, count: int | None = None) -> dict:
    k = config.items_by_id[item_id]
    v = {"id": item_id, "name": labels.item(item_id), "effect": k.effect, "summary": item_effect(config, item_id),
         "icon": f"assets/items/{item_id}.png"}
    if count is not None:
        v["count"] = count
    return v


def action_view(config: Config, labels: Labels, state: State, i: int, a) -> dict:
    t = type(a)
    v = {"i": i, "kind": a.NAME, "text": describe_action(config, labels, state, a), "random": is_random(state, a)}
    if t is ChooseStarter:
        v["label"] = labels.species(a.species_id)
        v["species"] = species_view(config, labels, a.species_id)
    elif t is Enter:
        loc = config.locations_by_id[a.location]
        v["label"] = labels.location(a.location)
        v["location"] = {
            "id": loc.id, "name": labels.location(loc.id), "base_level": loc.base_level,
            "encounter": pct(loc.encounter_chance_ppm), "useful_depth": loc.useful_depth,
            "max_depth": loc.max_depth,
        }
    elif t is Search:
        v["label"] = "Search"
    elif t is StepDown:
        v["label"] = f"Down to {state.depth + 1}"
    elif t is StepUp:
        v["label"] = f"Up to {state.depth - 1}"
    elif t is Bank:
        v["label"] = f"Bank ({len(state.carry)})"
    elif t is Exit:
        v["label"] = "To town"
    elif t is Catch:
        v["label"] = "Catch"
        v["chance"] = pct(catch_chance(config, state))
    elif t is Switch:
        c = fighters(state)[a.slot]
        v["label"] = labels.species(c.species)
        v["slot"] = a.slot
        v["creature"] = creature_view(config, labels, c)
    elif t is UseItem:
        c = fighters(state)[a.slot]
        v["item"] = item_view(config, labels, a.item_id)
        v["slot"] = a.slot
        v["creature"] = creature_view(config, labels, c)
        v["label"] = f"{labels.item(a.item_id)} > {labels.species(c.species)}"
    elif t is UseMove:
        v["move"] = move_view(config, labels, a.move_id)
        v["label"] = labels.move(a.move_id)
        m = config.moves_by_id.get(a.move_id)
        if m is not None and m.kind == "damage" and state.battle is not None:
            mult = config.battle.type_chart_ppm[m.type][config.species_by_id[state.battle.wild.species].type]
            v["effect"] = {2_000_000: "2x", 1_000_000: "1x", 500_000: "1/2x"}.get(mult, pct(mult))
        if a.target is not None:
            c = fighters(state)[a.target]
            v["target"] = a.target
            v["label"] += f" > {labels.species(c.species)}"
    return v


def view(config: Config, labels: Labels, state: State, log_len: int, random_actions: int) -> dict:
    actions = legal_actions(config, state)
    out = {
        "log_len": log_len,
        "timestamps": random_actions,
        "ruleset": config.ruleset_hash,
        "phase": state.phase,
        "depth": state.depth,
        "location": state.location,
        "location_name": labels.location(state.location) if state.location is not None else None,
        "max_depth": config.locations_by_id[state.location].max_depth if state.location is not None else None,
        "band": depth_band(state.depth),
        "chain": state.chain,
        "banked": len(state.bank),
        "fighter_slots": config.party.fighter_slots,
        "carry_slots": config.party.carry_slots,
        "prepared_moves": config.party.prepared_moves,
        "party": [creature_view(config, labels, c) for c in fighters(state)] if state.party else [],
        "carry": [creature_view(config, labels, c) for c in state.carry],
        "bank": [creature_view(config, labels, c) for c in state.bank] if state.phase == "town" else [],
        "battle": None,
        "actions": [action_view(config, labels, state, i, a) for i, a in enumerate(actions)],
        "can_set_party": state.phase == "town",
        "can_prepare": state.phase in ("town", "dive_idle"),
        "items": [item_view(config, labels, i.item, i.count) for i in state.items or ()],
        "has_items": config.items is not None,
    }
    if state.battle:
        b = state.battle
        out["battle"] = {"wild": creature_view(config, labels, b.wild), "active": b.active, "turn": b.turn,
                         "trainer": None}
        if b.trainer:
            out["battle"]["trainer"] = {
                "name": labels.trainer(state.location), "left": len(b.bench),
                "sprite": f"assets/trainers/{state.location}.png",
            }
    return out


def action_notes(config: Config, labels: Labels, before: State, after: State, action) -> list[str]:
    """What the player's own creature did this turn, for the lines before the results.

    The state shows only results, so a miss is inferred: a damaging move was
    used, the user was still standing and wasn't stunned, and the wild
    creature lost no HP.
    """
    if type(action) is not UseMove or before.battle is None:
        return []
    me_before = fighters(before)[before.battle.active]
    name = labels.species(me_before.species)
    notes = [f"{name} uses {labels.move(action.move_id)}!"]
    me_after = next(c for c in after.bank if c.id == me_before.id)
    if me_after.stun_guard > me_before.stun_guard and not me_after.fainted:
        return [f"{name} is stunned and can't act!"]
    kind = "basic" if action.move_id == config.battle.basic_strike.id else config.moves_by_id[action.move_id].kind
    wild_hp_after = after.battle.wild.hp if after.battle else None
    if kind in ("basic", "damage") and wild_hp_after == before.battle.wild.hp and not me_after.fainted:
        notes.append("It missed.")
    return notes


def battle_outcome(before: State, after: State) -> str | None:
    """How a battle ended on this action: caught, win or loss (None if it didn't end)."""
    if before.battle is None or after.battle is not None:
        return None
    if len(after.carry) > len(before.carry):
        return "caught"
    if before.battle.trainer:
        return "win" if (after.chain, after.depth) == (before.chain, before.depth) else "loss"
    return "win" if after.chain == before.chain + 1 else "loss"
