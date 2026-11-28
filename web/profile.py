"""A player's profile: their avatar, saved teams, favourite creatures, chat
name and friends. Presentation only.

None of it is part of the game: it isn't in the save's action log, the
engine never sees it, and it changes no outcome. Loading a team into your
party still takes a `set_party` action like any other party change. The
profile lives beside the save as `<save>.profile.json`, so it survives a
ruleset change (the save is archived, the profile stays) and shows on the
Account page with the account's other files.

An avatar is a handful of small integers, one per part, each an index into
the options the client draws (web/static/avatar.js). A team is a name and
an ordered list of creature ids; favourites are a list of creature ids. The
name is what others see in chat (web/chat.py), or null until you pick one.
Friends are the accounts you've starred in chat, by account id so a star
survives a change of name; only you see them.
Anything out of range, missing or extra is refused, never clamped. Whether
the ids are creatures you own is checked by the server, which knows the save.
"""

import hashlib
import json
import os
import re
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


# Limits on what a profile holds. Presentation, not rules, so they live here
# rather than in the ruleset config (changing them changes no ruleset hash).
MAX_TEAMS = 8
TEAM_NAME_CHARS = 24
MAX_FAVOURITES = 1000
MAX_FRIENDS = 200
ACCOUNT_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
NAME_CHARS = (3, 16)
NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
# Names that would read as the game or its staff speaking.
RESERVED_NAMES = {"admin", "owner", "server", "system", "creaturedive", "creature_dive", "moderator", "mod"}
KEYS = ("avatar", "teams", "favourites", "name", "friends")


def path_for(save_path: Path) -> Path:
    return save_path.with_name(save_path.stem + ".profile.json")


def default(account_id: str) -> dict:
    """A starting look, different for each account (from its id), so a new
    player isn't one of many identical figures."""
    h = hashlib.sha256(b"creature_dive avatar v1:" + account_id.encode()).digest()
    return {name: h[i] % n for i, (name, n) in enumerate(FIELDS)}


def check_avatar(avatar) -> dict:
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


def _ids(xs, what: str, most: int) -> list[int]:
    if type(xs) is not list:
        raise ValueError(f"{what} is a list of creature ids")
    if len(xs) > most:
        raise ValueError(f"{what} holds at most {most} creatures")
    for x in xs:
        if type(x) is not int or x < 0:
            raise ValueError(f"{what}: creature ids are whole numbers from 0")
    if len(set(xs)) != len(xs):
        raise ValueError(f"{what} lists a creature twice")
    return list(xs)


def check_teams(teams, fighter_slots: int) -> list[dict]:
    """Saved teams, if each has a name and 1 to fighter_slots distinct ids."""
    if type(teams) is not list:
        raise ValueError("teams is a list")
    if len(teams) > MAX_TEAMS:
        raise ValueError(f"you can keep at most {MAX_TEAMS} teams")
    out = []
    for t in teams:
        if type(t) is not dict or set(t) != {"name", "ids"}:
            raise ValueError("a team is a name and a list of ids")
        name = t["name"]
        if type(name) is not str or name != name.strip() or not 1 <= len(name) <= TEAM_NAME_CHARS or not name.isprintable():
            raise ValueError(f"a team's name is 1 to {TEAM_NAME_CHARS} printable characters, with no spaces at the ends")
        ids = _ids(t["ids"], f"team {name}", fighter_slots)
        if not ids:
            raise ValueError(f"team {name} has no creatures")
        out.append({"name": name, "ids": ids})
    if len({t["name"] for t in out}) != len(out):
        raise ValueError("two teams have the same name")
    return out


def check_favourites(favourites) -> list[int]:
    return _ids(favourites, "favourites", MAX_FAVOURITES)


def check_name(name) -> str:
    """A chat name: 3 to 16 letters, digits, _ or -, starting with a letter."""
    lo, hi = NAME_CHARS
    if type(name) is not str or not lo <= len(name) <= hi or not NAME_RE.fullmatch(name):
        raise ValueError(f"A name is {lo} to {hi} letters, digits, _ or -, starting with a letter.")
    if name.lower() in RESERVED_NAMES:
        raise ValueError(f"{name} is reserved. Pick another name.")
    return name


def check_friends(friends) -> list[str]:
    """Starred accounts: up to MAX_FRIENDS distinct account ids."""
    if type(friends) is not list:
        raise ValueError("friends is a list of account ids")
    if len(friends) > MAX_FRIENDS:
        raise ValueError(f"you can star at most {MAX_FRIENDS} friends")
    for f in friends:
        if type(f) is not str or not ACCOUNT_RE.fullmatch(f):
            raise ValueError("friends: an account id is 1 to 64 letters, digits, _ or -")
    if len(set(friends)) != len(friends):
        raise ValueError("friends lists an account twice")
    return list(friends)


def check(prof, fighter_slots: int) -> dict:
    """The whole profile, if every part is valid; otherwise ValueError."""
    if type(prof) is not dict or set(prof) != set(KEYS):
        raise ValueError(f"a profile has exactly: {', '.join(KEYS)}")
    return {
        "avatar": check_avatar(prof["avatar"]),
        "teams": check_teams(prof["teams"], fighter_slots),
        "favourites": check_favourites(prof["favourites"]),
        "name": None if prof["name"] is None else check_name(prof["name"]),
        "friends": check_friends(prof["friends"]),
    }


def load(save_path: Path, account_id: str, fighter_slots: int) -> dict:
    """The stored profile. A new account starts with its default avatar, and
    an older file starts with whatever parts it lacks empty."""
    fresh = {"avatar": default(account_id), "teams": [], "favourites": [], "name": None, "friends": []}
    p = path_for(save_path)
    if not p.exists():
        return fresh
    stored = json.loads(p.read_text())
    return check({**fresh, **stored}, fighter_slots)


def save(save_path: Path, prof: dict, fighter_slots: int) -> dict:
    prof = check(prof, fighter_slots)
    p = path_for(save_path)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(prof, sort_keys=True) + "\n")
    os.replace(tmp, p)
    return prof
