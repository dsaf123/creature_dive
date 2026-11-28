"""Chat rooms, joined and left as you move, like IRC channels.

One room for town and one for each place. Where you are in the game decides
your room: entering a place parts town and joins that place's room, and
going back to town does the reverse. Diving deeper keeps you in the same
room. A page that stops asking (closed, or hidden for a while) leaves after
IDLE_SECONDS.

Joins and parts are kept apart from what people say, each in its own short
history, so a busy room's comings and goings never push real lines out.
Pages hide them unless the player asks to see them, and show who's here as a
list instead, with the player's friends first. A friend is a private star:
you mark a name, it's kept in your profile by account id (so it survives a
/nick), and nobody is told. (Owner decisions, 2026-11-27.)

Chat is outside the game. The engine never sees it, nothing of it goes in
a save, and it changes no outcome. Rooms keep their last HISTORY lines in
memory only, so a restart clears them. You need a display name to speak
(`/nick`), which is kept in your profile; without one you can still read.
The owner can mute an account; mutes are kept on disk (by account id) so
they survive a restart. (Owner decisions, 2026-11-27: rooms per place plus
town, built into this server, chosen display names, recent lines in memory
with owner mutes.)

Standard library only. Waiting for new lines is a long poll: a request
waits up to WAIT_SECONDS on a condition variable and returns as soon as its
room has something new, or its player has moved.
"""

import json
import os
import threading
import time
from collections import deque
from pathlib import Path

from . import profile

# Presentation and server limits, not game rules: they live here, not in the
# ruleset config, so changing them changes no ruleset hash.
HISTORY = 50          # lines each room keeps, in memory only
IDLE_SECONDS = 60     # a page that hasn't asked for this long has left
WAIT_SECONDS = 25     # how long a poll waits for something new
TEXT_CHARS = 200      # longest line
BURST = 5             # at most BURST lines ...
BURST_SECONDS = 10    # ... in this many seconds
PRESENCE = ("join", "part")  # kinds kept apart from what people say


class ChatError(ValueError):
    """A line or command that's refused, with a message for the player."""


def check_text(text) -> str:
    if type(text) is not str:
        raise ChatError("Send some text.")
    text = text.strip()
    if not text:
        raise ChatError("Send some text.")
    if len(text) > TEXT_CHARS:
        raise ChatError(f"Lines are at most {TEXT_CHARS} characters.")
    if not text.isprintable():
        raise ChatError("Lines can't hold control characters.")
    return text


class Hub:
    """Every room, who is in each, and the recent lines. Thread-safe."""

    def __init__(self, names: dict[str, str] | None = None, owners=(), mutes_path: Path | None = None,
                 clock=time.time, wait_clock=time.monotonic):
        self.cond = threading.Condition()
        self.clock = clock            # for the time on each line
        self.wait_clock = wait_clock  # for waits and idling, which mustn't jump
        self.seq = 0
        self.rooms: dict[str, deque] = {}     # what people say, per room
        self.presence: dict[str, deque] = {}  # joins and parts, per room
        self.here: dict[str, dict] = {}  # account -> {"room", "seen"}
        self.name_of: dict[str, str] = {}
        self.owner_of: dict[str, str] = {}  # lower-case name -> account
        for account_id, name in (names or {}).items():
            if name is not None:
                self._set_name(account_id, name)
        self.owners = set(owners)
        self.mutes_path = mutes_path
        self.muted: set[str] = set()
        if mutes_path is not None and mutes_path.exists():
            self.muted = set(json.loads(mutes_path.read_text())["muted"])
        self.sent: dict[str, deque] = {}

    # ---------------------------------------------------------------- names

    def _set_name(self, account_id: str, name: str) -> None:
        old = self.name_of.get(account_id)
        if old is not None:
            del self.owner_of[old.lower()]
        self.name_of[account_id] = name
        self.owner_of[name.lower()] = account_id

    def name(self, account_id: str) -> str | None:
        with self.cond:
            return self.name_of.get(account_id)

    def lookup(self, name) -> str:
        """The account that has a display name (ignoring case); raises ChatError."""
        with self.cond:
            target = self.owner_of.get(name.lower()) if type(name) is str else None
            if target is None:
                raise ChatError(f"Nobody is called {name or '(nobody)'}.")
            return target

    def claim(self, account_id: str, name) -> str:
        """Take a display name for an account, if it's valid and nobody else
        has it (ignoring case). Returns the name; raises ChatError."""
        try:
            name = profile.check_name(name)
        except ValueError as e:
            raise ChatError(str(e)) from None
        with self.cond:
            holder = self.owner_of.get(name.lower())
            if holder is not None and holder != account_id:
                raise ChatError(f"{name} is taken. Pick another name.")
            old = self.name_of.get(account_id)
            self._set_name(account_id, name)
            if old != name and account_id in self.here:
                self._emit(self.here[account_id]["room"], "nick", old or name, account_id, text=name)
        return name

    def release(self, account_id: str, back_to: str | None) -> None:
        """Undo a claim (the profile couldn't be saved)."""
        with self.cond:
            old = self.name_of.pop(account_id, None)
            if old is not None:
                self.owner_of.pop(old.lower(), None)
            if back_to is not None:
                self._set_name(account_id, back_to)

    # ---------------------------------------------------------------- rooms

    def _emit(self, room: str, kind: str, name: str, account_id: str, **extra) -> dict:
        self.seq += 1
        ev = {"seq": self.seq, "kind": kind, "name": name, "time": int(self.clock()), **extra}
        if account_id in self.owners:
            ev["op"] = True
        kept = self.presence if kind in PRESENCE else self.rooms
        kept.setdefault(room, deque(maxlen=HISTORY)).append(ev)
        self.cond.notify_all()
        return ev

    def _sweep(self) -> None:
        now = self.wait_clock()
        for account_id, h in list(self.here.items()):
            if now - h["seen"] > IDLE_SECONDS:
                self._part(account_id, "idle")

    def _part(self, account_id: str, why: str) -> None:
        h = self.here.pop(account_id, None)
        name = self.name_of.get(account_id)
        if h is not None and name is not None:
            self._emit(h["room"], "part", name, account_id, why=why)

    def _place(self, account_id: str, room: str) -> None:
        """Note that the account's page is open in `room`: joins and parts as
        it moves. An account without a name reads without being listed."""
        name = self.name_of.get(account_id)
        if name is None:
            return
        h = self.here.get(account_id)
        if h is None:
            self.here[account_id] = {"room": room, "seen": self.wait_clock()}
            self._emit(room, "join", name, account_id)
            return
        h["seen"] = self.wait_clock()
        if h["room"] != room:
            self._emit(h["room"], "part", name, account_id, why="moved")
            h["room"] = room
            self._emit(room, "join", name, account_id)

    def moved(self, account_id: str, room: str) -> None:
        """The player's game moved them (entered a place, went to town). Only
        a player whose page is in a room is moved; the rest join on their next poll."""
        with self.cond:
            if account_id in self.here:
                self._place(account_id, room)

    def forget(self, account_id: str) -> None:
        """The account was deleted: it leaves, and its name and any mute go."""
        with self.cond:
            self._part(account_id, "quit")
            old = self.name_of.pop(account_id, None)
            if old is not None:
                self.owner_of.pop(old.lower(), None)
            self.sent.pop(account_id, None)
            if account_id in self.muted:
                self.muted.discard(account_id)
                self._save_mutes()

    def _save_mutes(self) -> None:
        if self.mutes_path is not None:
            tmp = self.mutes_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"muted": sorted(self.muted)}) + "\n")
            os.replace(tmp, self.mutes_path)

    def leave(self, account_id: str) -> None:
        """The page closed."""
        with self.cond:
            self._part(account_id, "quit")

    def _events(self, room: str, since: int) -> list[dict]:
        new = [e for kept in (self.rooms, self.presence) for e in kept.get(room, ()) if e["seq"] > since]
        return sorted(new, key=lambda e: e["seq"])

    def _snapshot(self, account_id: str, room: str, since: int, friends) -> dict:
        friends = friends()
        here = [a for a, h in self.here.items() if h["room"] == room and a in self.name_of]
        members = [self.name_of[a] for a in sorted(here, key=lambda a: (a not in friends, self.name_of[a].lower()))]
        return {
            "room": room,
            "events": self._events(room, since),
            "seq": self.seq,
            "members": members,  # your friends first, then everyone else, each by name
            "friends": sorted((self.name_of[a] for a in friends if a in self.name_of), key=str.lower),
            "name": self.name_of.get(account_id),
            "muted": account_id in self.muted,
            "owner": account_id in self.owners,
        }

    def poll(self, account_id: str, room: str, since: int, wait: float = WAIT_SECONDS, friends=frozenset) -> dict:
        """What's new in the account's room after line `since`, waiting up to
        `wait` seconds for something. If the player moves while waiting, it
        returns at once with the new room's lines. `friends()` gives the
        player's starred account ids, which sort first in the list of who's
        here; it's asked when the poll returns, so a star made while the poll
        waited shows at once."""
        deadline = self.wait_clock() + wait
        with self.cond:
            self._sweep()
            self._place(account_id, room)
            while True:
                h = self.here.get(account_id)
                if h is not None and h["room"] != room:
                    room, since = h["room"], 0
                    break
                if self._events(room, since):
                    break
                left = deadline - self.wait_clock()
                if left <= 0:
                    break
                self.cond.wait(left)
            return self._snapshot(account_id, room, since, friends)

    # ---------------------------------------------------------------- speaking

    def say(self, account_id: str, room: str, text) -> dict:
        """Post a line, or run a command (/me, /mute, /unmute). Raises ChatError."""
        text = check_text(text)
        with self.cond:
            name = self.name_of.get(account_id)
            if name is None:
                raise ChatError("Pick a name first: /nick YourName")
            cmd, _, rest = text.partition(" ")
            rest = rest.strip()
            if cmd in ("/mute", "/unmute"):
                return self._mute(account_id, room, cmd == "/mute", rest)
            if text.startswith("/") and cmd != "/me":
                raise ChatError(f"No such command: {cmd}. Try /me, /nick or /who.")
            if account_id in self.muted:
                raise ChatError("You've been muted in chat.")
            now = self.wait_clock()
            q = self.sent.setdefault(account_id, deque())
            while q and now - q[0] >= BURST_SECONDS:
                q.popleft()
            if len(q) >= BURST:
                raise ChatError(f"Slow down: at most {BURST} lines in {BURST_SECONDS} seconds.")
            if cmd == "/me" and not rest:
                raise ChatError("Say what you do: /me waves")
            q.append(now)
            self._sweep()
            self._place(account_id, room)
            if cmd == "/me":
                return self._emit(room, "me", name, account_id, text=rest)
            return self._emit(room, "say", name, account_id, text=text)

    def _mute(self, account_id: str, room: str, on: bool, who: str) -> dict:
        if account_id not in self.owners:
            raise ChatError("Only the owner can mute.")
        target = self.owner_of.get(who.lower())
        if target is None:
            raise ChatError(f"Nobody is called {who or '(nobody)'}.")
        if target in self.owners:
            raise ChatError("The owner can't be muted.")
        if (target in self.muted) == on:
            raise ChatError(f"{self.name_of[target]} is already {'muted' if on else 'not muted'}.")
        (self.muted.add if on else self.muted.discard)(target)
        self._save_mutes()
        return self._emit(room, "mute" if on else "unmute", self.name_of[account_id], account_id, text=self.name_of[target])
