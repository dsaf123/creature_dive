"""The account page: everything stored for an account, two ways.

Friendly: who the account is, what it owns, its timestamps and where each
piece of data lives. Raw: the exact bytes of each stored file, plus the
state the log replays to (computed, not stored), so anyone can check them.

Only files that belong to this account are ever served: the save, its
timestamps, its profile (the avatar), and archived saves for older rulesets
beside them.
"""

import hashlib
from pathlib import Path

from cli.render import Labels
from engine import canonical
from engine.actions import action_obj
from engine.state import State, state_hash, state_obj

from . import tools

DRAND_URL = "https://api.drand.sh/52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971/public/{}"
EXPLORERS = {"base-sepolia": "https://sepolia.basescan.org", "base": "https://basescan.org"}
RECENT = 60
STATE_FILE = "state.json"  # the computed state, offered beside the stored files


def account_id(path: Path) -> str:
    stem = path.stem
    return stem[: -len("-public")] if stem.endswith("-public") else stem


def files(path: Path) -> list[Path]:
    """This account's stored files: the save, its timestamps, its profile
    (the avatar, presentation only), archived saves."""
    stem = path.stem
    out = [path, path.with_name(stem + ".stamps.json"), path.with_name(stem + ".profile.json")]
    out += sorted(path.parent.glob(f"{stem}-ruleset-*.json"))
    return [p for p in out if p.is_file()]


def describe(labels: Labels, action) -> str:
    a = action_obj(action)
    kind = a["type"]
    if kind == "choose_starter":
        return f"Chose {labels.species(a['species_id'])} as a starter"
    if kind == "use_move":
        return f"Used {labels.move(a['move_id'])}"
    if kind == "use_item":
        return f"Used {labels.item(a['item_id'])}"
    if kind == "enter":
        return f"Entered {labels.location(a['location'])}"
    return {
        "set_party": "Set the party", "prepare_moves": "Prepared moves", "step_down": "Stepped down",
        "step_up": "Stepped up", "search": "Searched", "bank": "Banked", "exit": "Left for town",
        "switch": "Switched fighters", "catch": "Tried a catch",
    }.get(kind, kind)


def _creature(labels: Labels, c, party: tuple) -> dict:
    return {
        "id": c.id,
        "name": labels.species(c.species),
        "level": c.level,
        "xp": c.xp,
        "shiny": c.shiny,
        "moves": [labels.move(m) for m in c.known],
        "prepared": [labels.move(m) for m in c.prepared],
        "fighter": c.id in party,
        "sprite": f"assets/species/{c.species}{'_shiny' if c.shiny else ''}.png",
    }


def account(labels: Labels, session, history: tools.History, relay: dict | None = None) -> dict:
    s = session
    state: State = s.state
    stamps = s.stamps.get("stamps", []) if s.public else []
    genesis_stamp = s.stamps.get("genesis") if s.public else None
    network = (genesis_stamp or {}).get("network") or (stamps[-1]["network"] if stamps else None)
    explorer = EXPLORERS.get(network, "")
    by_index = {e.index: e for e in s.log}

    def stamp_row(st: dict) -> dict:
        entry = by_index.get(st["index"])
        tx = st.get("tx")
        return {
            "index": st["index"],
            "did": describe(labels, entry.action) if entry else "",
            "time": st["time"],
            "mode": st["mode"],
            "dice_round": st["dice_round"],
            "dice_url": DRAND_URL.format(st["dice_round"]),
            "tx": tx,
            "tx_url": f"{explorer}/tx/{tx}" if tx and explorer else None,
        }

    stamps_file = s.path.with_name(s.path.stem + ".stamps.json")
    stored = []
    for p in files(s.path):
        kind = ("save" if p == s.path else "timestamps" if p == stamps_file else "profile" if p.name.endswith(".profile.json")
                else "archived timestamps" if p.name.endswith(".stamps.json") else "archived save")
        data = p.read_bytes()
        stored.append({"name": p.name, "kind": kind, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})

    return {
        "ok": True,
        "account": account_id(s.path),
        "seed": s.seed.hex(),
        "ruleset": s.config.ruleset_hash,
        "genesis": s.genesis,
        "head": s.head,
        "state_hash": state_hash(state),
        "dice": "public" if s.public else "mock",
        "relay": relay,
        "actions": len(s.log),
        "random_actions": s.random_actions,
        "started": genesis_stamp["time"] if genesis_stamp else None,
        "postings": len({st.get("tx") for st in stamps if st.get("tx")}),
        "timestamps": [stamp_row(st) for st in stamps[-RECENT:]][::-1],
        "timestamps_total": len(stamps),
        "genesis_stamp": {
            "time": genesis_stamp["time"],
            "tx": genesis_stamp.get("tx"),
            "tx_url": f"{explorer}/tx/{genesis_stamp['tx']}" if genesis_stamp.get("tx") and explorer else None,
        } if genesis_stamp else None,
        "trainer": tools.trainer(state, history, s.random_actions),
        "bank": [_creature(labels, c, state.party) for c in state.bank],
        "carry": [_creature(labels, c, ()) for c in state.carry],
        "items": [{"name": labels.item(i.item), "count": i.count, "icon": f"assets/items/{i.item}.png"}
                  for i in state.items or ()],
        "files": stored + [{"name": STATE_FILE, "kind": "computed", "bytes": None, "sha256": None}],
    }


def raw_file(session, name: str) -> tuple[bytes, str] | None:
    """A stored file's exact bytes, or the computed state; None if it isn't this account's."""
    if name == STATE_FILE:
        return canonical.encode(state_obj(session.state)) + b"\n", "application/json"
    for p in files(session.path):
        if p.name == name:
            return p.read_bytes(), "application/json"
    return None
