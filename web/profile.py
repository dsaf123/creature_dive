"""A player's profile: how their avatar looks. Presentation only.

The avatar isn't part of the game: it isn't in the save's action log, the
engine never sees it, and it changes no outcome. It lives beside the save as
`<save>.profile.json`, so it survives a ruleset change (the save is archived,
the profile stays) and shows on the Account page with the account's other
files.

An avatar is a handful of small integers, one per part, each an index into
the options the client draws (web/static/avatar.js). Out-of-range or missing
parts are refused, never clamped.
"""

import hashlib
import json
import os
from pathlib import Path

# Each part and how many options it has. web/static/avatar.js draws them, in
# the same order; the two must agree.
FIELDS = (
    ("skin", 6),
    ("hair", 6),
    ("hair_colour", 8),
    ("hat", 4),
    ("hat_colour", 10),
    ("jacket", 10),
    ("trousers", 6),
    ("extra", 3),
    ("extra_colour", 10),
)


def path_for(save_path: Path) -> Path:
    return save_path.with_name(save_path.stem + ".profile.json")


def default(account_id: str) -> dict:
    """A starting look, different for each account (from its id), so a new
    player isn't one of many identical figures."""
    h = hashlib.sha256(b"creature_dive avatar v1:" + account_id.encode()).digest()
    return {name: h[i] % n for i, (name, n) in enumerate(FIELDS)}


def check(avatar) -> dict:
    """The avatar, if every part is present and in range; otherwise ValueError."""
    if type(avatar) is not dict:
        raise ValueError("the avatar is an object of parts")
    names = [name for name, _ in FIELDS]
    extra = sorted(set(avatar) - set(names))
    if extra:
        raise ValueError(f"no such avatar part: {', '.join(extra)}")
    out = {}
    for name, n in FIELDS:
        v = avatar.get(name)
        if type(v) is not int or not 0 <= v < n:
            raise ValueError(f"avatar part {name} must be a whole number from 0 to {n - 1}")
        out[name] = v
    return out


def load(save_path: Path, account_id: str) -> dict:
    p = path_for(save_path)
    if not p.exists():
        return default(account_id)
    return check(json.loads(p.read_text())["avatar"])


def save(save_path: Path, avatar: dict) -> dict:
    avatar = check(avatar)
    p = path_for(save_path)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"avatar": avatar}, sort_keys=True) + "\n")
    os.replace(tmp, p)
    return avatar
