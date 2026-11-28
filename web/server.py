"""A small local HTTP server for the handheld front end. Standard library only.

The browser never runs the rules. It asks for the current view, and it sends
back the index of a legal action (or a party or move list). The server
plays it through the same Session as the text client, so the save on disk
is the same replayable action log.

    GET  /api/view                          the current view
    POST /api/act      {"log_len", "i"}     play legal action i
    POST /api/party    {"log_len", "ids"}   set_party
    POST /api/prepare  {"log_len", "creature", "moves"}   prepare_moves
    POST /api/verify   {}                   replay the save file and compare
    GET  /api/log?before=N&count=M          a page of the save file's raw log entries
    GET  /api/turnaround?risk=5             the turnaround depth at that loss risk, and
                                            the chance to get home from here
    GET  /api/account                       everything stored for the account (see /account.html)
    GET  /api/account/file?name=F           one of its files, byte for byte (&download=1 to save it)
    GET  /api/costs                         the cost record's report (public; see /costs)
    GET  /api/profile                       the avatar, saved teams and favourites, and the avatar's parts
    POST /api/profile  {"avatar"?, "teams"?, "favourites"?}   change any of them (presentation only)
    GET  /api/chat?room=R&since=N&wait=S    your room's chat lines after N, waiting up to S seconds (web/chat.py)
    POST /api/chat     {"text"}             say a line, or /me, /nick NAME, /mute NAME, /unmute NAME
    POST /api/chat/leave {}                 the page is closing: leave the room now
    POST /api/chat/friend {"name", "on"}    star (or unstar) a player by chat name; only you see it

log_len must match the save's log length, so a double press or a stale tab
can't play an action twice.

With a password set (python -m web --password-env NAME), every request but
GET /healthz, /costs, /api/costs, /about, /privacy, /terms and the sign-in page needs a session cookie
(from POST /login) or HTTP basic auth with that password (any user name). Pages without either are
sent to /login; API calls get 401 and the page goes there itself.
"""

import base64
import hmac
import json
import mimetypes
import secrets
import sys
import threading
import time
from dataclasses import replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs, quote, unquote

from cli.render import Labels, describe_change
from cli.savefile import Session
from engine.actions import PrepareMoves, SetParty
from engine.errors import EngineError
from engine.legal import legal_actions
from engine.rules import is_random

from engine.state import state_hash
from sim.turnaround import home_chance, trip_start, turnaround

from . import account, chat, profile, tools
from .accounts import sign, unsign
from .estimates import Estimates
from .view import action_notes, battle_outcome, view

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
ASSETS = HERE.parent / "skin" / "assets"
COOKIE = "cd_session"
SESSION_DAYS = 365
LOGIN_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Creature Dive · sign in</title>
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: #15132a;
         color: #e8e6ff; font: 16px/1.4 system-ui, sans-serif; }
  form, .signin { width: min(320px, calc(100vw - 32px)); display: grid; gap: 12px; }
  .signin form { width: auto; }
  h1 { margin: 0 0 4px; font-size: 22px; }
  input, button { font: inherit; padding: 12px; border-radius: 10px; border: 1px solid #4a4680; }
  input { background: #221f40; color: inherit; }
  button { background: #e0457b; color: #fff; border: 0; font-weight: 600; }
  .bad { color: #ff8fa3; margin: 0; }
  .links { margin: 4px 0 0; font-size: 14px; color: #a29fcc; text-align: center; }
  .links a { color: #c9c6f5; }
</style></head>
<body><form method="post" action="/login">
  <h1>Creature Dive</h1>
  <input type="hidden" name="next" value="{next}">
  <input type="password" name="password" placeholder="Password" autocomplete="current-password" autofocus required>
  {error}
  <button type="submit">Sign in</button>
  <p class="links"><a href="/about">About</a> · <a href="/privacy">Privacy</a> · <a href="/terms">Terms</a></p>
</form></body></html>
"""


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _int_list(value, what: str) -> tuple[int, ...]:
    if type(value) is not list or any(type(v) is not int for v in value):
        raise ApiError(400, f"{what} must be a list of integers")
    return tuple(value)


class App:
    """The game behind the API. One session; calls are serialized by a lock."""

    def __init__(self, session: Session, labels: Labels, costs=None):
        self.session = session
        self.labels = labels
        self.costs = costs  # with public dice: a callable that returns the cost report
        self.lock = threading.Lock()
        self.history = tools.History.from_log(session.config, session.seed, session.log, session.dice, session.rounds())
        self.estimates = Estimates()
        self.daily_limit: int | None = None  # timestamps a day, for open sign-up
        self.identity: dict | None = None  # who signed in, on a multi-account server
        self.clock = time.time
        self.profile = profile.load(session.path, account.account_id(session.path), session.config.party.fighter_slots)
        self.on_move = None  # told the chat room after each action, on a server with chat
        self.closed = False  # the account was deleted; nothing more is written
        self.deletable = False  # can its player delete it (a signed-in account, not the owner's)

    def view(self) -> dict:
        s, c, lb = self.session, self.session.config, self.labels
        out = view(c, lb, s.state, len(s.log), s.random_actions)
        out["tools"] = {
            "map": tools.depth_map(c, lb, s.state, self.history) if s.state.phase != "setup" else None,
            "battle": tools.battle_calc(c, lb, s.state),
            "dex": tools.dex(c, lb, s.state, self.history),
            "trainer": tools.trainer(s.state, self.history, s.random_actions),
            "proof": tools.proof(c, s),
            "types": tools.type_chart(c, lb),
        }
        if out["battle"]:
            out["battle"]["wild"]["dex"] = tools.wild_dex_status(s.state, self.history)
        out["account"] = s.path.stem
        out.update({k: v for k, v in self.profile.items() if k != "friends"})  # avatar, teams, favourites, name
        out["profile_limits"] = {"teams": profile.MAX_TEAMS, "team_name": profile.TEAM_NAME_CHARS}
        return out

    @property
    def avatar(self) -> dict:
        return self.profile["avatar"]

    def set_profile(self, body: dict) -> dict:
        """Change any of the profile's parts: {"avatar"?, "teams"?, "favourites"?}.
        Teams and favourites may only name creatures you have banked."""
        # The chat name changes with /nick, which checks it's free; friends with a star in chat.
        settable = [k for k in profile.KEYS if k not in ("name", "friends")]
        unknown = sorted(set(body) - set(settable))
        if unknown or not body:
            raise ApiError(400, f"send any of: {', '.join(settable)}")
        owned = {c.id for c in self.session.state.bank}
        named = [i for t in body.get("teams", []) if type(t) is dict and type(t.get("ids")) is list for i in t["ids"]]
        if type(body.get("favourites")) is list:
            named += body["favourites"]
        stray = sorted({i for i in named if type(i) is int and i not in owned})
        if stray:
            raise ApiError(400, f"not a creature you've banked: {', '.join(map(str, stray))}")
        try:
            self.profile = profile.save(self.session.path, {**self.profile, **body}, self.session.config.party.fighter_slots)
        except ValueError as e:
            raise ApiError(400, str(e)) from None
        return {"ok": True, **self.profile}

    def set_name(self, name: str) -> None:
        """Keep the chat name (already claimed in the hub) in the profile."""
        self.profile = profile.save(self.session.path, {**self.profile, "name": name}, self.session.config.party.fighter_slots)

    def set_friend(self, account_id: str, on: bool) -> list[str]:
        """Star or unstar an account in chat. Refuses a star that's already
        there, or one that isn't, rather than doing nothing."""
        friends = self.profile["friends"]
        if (account_id in friends) == on:
            raise ApiError(400, "Already one of your friends." if on else "Not one of your friends.")
        friends = friends + [account_id] if on else [f for f in friends if f != account_id]
        try:
            self.profile = profile.save(self.session.path, {**self.profile, "friends": friends},
                                        self.session.config.party.fighter_slots)
        except ValueError as e:
            raise ApiError(400, str(e)) from None
        return friends

    def prune_friends(self, exists) -> None:
        """Drop stars on accounts that no longer exist."""
        kept = [f for f in self.profile["friends"] if exists(f)]
        if kept != self.profile["friends"] and not self.closed:
            self.profile = profile.save(self.session.path, {**self.profile, "friends": kept},
                                        self.session.config.party.fighter_slots)

    def chat_room(self) -> str:
        """The chat room for where the player is: town, or the place they're in."""
        st = self.session.state
        return "town" if st.phase in ("setup", "town") else f"place-{st.location}"

    def room_name(self, room: str) -> str:
        return "Town" if room == "town" else self.labels.location(int(room.split("-", 1)[1]))

    def save_log(self, query: dict) -> dict:
        def num(key):
            v = query.get(key)
            if v is None:
                return None
            if not (v.isascii() and v.isdigit()):
                raise ApiError(400, f"{key} must be a whole number")
            return int(v)

        count = num("count")
        try:
            page = tools.save_log(self.labels, self.session, num("before"), 25 if count is None else count)
        except (EngineError, OSError) as e:
            raise ApiError(400, f"can't read the save: {e}") from None
        return {"ok": True, "log": page}

    def turnaround(self, query: dict) -> dict:
        """The turnaround depth for the place you're in, at a loss risk (1-50%).

        Slow to compute, so it runs in the background: "working" means ask
        again shortly. The trip it simulates starts restored at depth 0 with
        your chain and items, so it only changes when those or your party do.
        """
        raw = query.get("risk", "5")
        if not (raw.isascii() and raw.isdigit()) or not 1 <= int(raw) <= 50:
            raise ApiError(400, "risk must be a whole percent from 1 to 50")
        risk = int(raw)
        c, state = self.session.config, self.session.state
        if state.location is None or not state.party:
            return {"ok": True, "status": "none", "risk": risk}
        start = replace(trip_start(c, state), carry=())
        out = {"ok": True, "risk": risk, "location": state.location}
        t = self.estimates.get(("turn", state_hash(start), risk), lambda: turnaround(c, start, risk))
        if t is None:
            out["status"] = "working"
        elif isinstance(t, dict):
            out["status"] = "error"
            out["error"] = t["error"]
        else:
            out.update(status="ready", depth=t.depth, loss_pct=t.loss_pct, trials=t.trials, capped=t.capped,
                       useful_depth=c.locations_by_id[state.location].useful_depth)
        if state.phase == "dive_idle" and state.depth > 0:
            h = self.estimates.get(("home", state_hash(state)), lambda: home_chance(c, state))
            out["home_pct"] = h if isinstance(h, int) else None
            if h is None:
                out["status"] = "working"
        return out

    def account(self) -> dict:
        status = getattr(getattr(self.session.public, "relay", None), "status", None)
        relay = status() if status else None
        if relay:
            relay["address_url"] = f"{account.EXPLORERS.get(relay['network'], '')}/address/{relay['address']}"
        out = account.account(self.labels, self.session, self.history, relay)
        out["identity"] = self.identity
        out["daily_limit"] = self.daily_limit
        out["used_today"] = self.used_today()
        out["deletable"] = self.deletable
        return out

    def used_today(self) -> int:
        """Timestamps since midnight UTC."""
        day = int(self.clock()) // 86400 * 86400
        return sum(1 for st in self.session.stamps.get("stamps", []) if st["time"] >= day)

    def cost_report(self) -> dict:
        if self.costs is None:
            return {"ok": True, "enabled": False}
        return {"ok": True, "enabled": True, **self.costs()}

    def verify(self) -> dict:
        return {"ok": True, "verify": tools.verify(self.session.config, self.session)}

    def _play(self, body: dict, action_for) -> dict:
        s = self.session
        if body.get("log_len") != len(s.log):
            raise ApiError(409, "the game moved on; refresh")
        before = s.state
        action = action_for(body)
        if self.daily_limit is not None and s.public and is_random(s.state, action):
            if self.used_today() >= self.daily_limit:
                raise ApiError(429, f"That's today's {self.daily_limit} timestamps for this account. "
                                    "They reset at midnight UTC.")
        timed = s.public is not None and is_random(s.state, action)
        started = time.time()
        try:
            s.play(action)
        except EngineError as e:
            raise ApiError(400, f"not allowed: {e}") from None
        except (RuntimeError, TimeoutError, OSError) as e:  # the relay or drand, with public dice
            raise ApiError(503, f"Couldn't get a timestamp for that, so nothing happened. Try again. ({e})") from None
        self.history.observe(before, s.state)
        if self.on_move is not None:
            self.on_move(self.chat_room())
        notes = action_notes(s.config, self.labels, before, s.state, action)
        notes += describe_change(s.config, self.labels, before, s.state)
        outcome = battle_outcome(before, s.state)
        out = {"ok": True, "notes": notes, "outcome": outcome, "view": self.view()}
        if timed:
            out["timing"] = self._timing(started, time.time())
        return out

    def _timing(self, started: float, finished: float) -> dict:
        """Where a random action's wait went: getting the timestamp, then the
        dice round it was given (k seconds after the posting, rounded up to
        drand's next round)."""
        stamp = self.session.stamps["stamps"][-1]
        last = getattr(self.session.public.timing, "last", None) or {"posted": finished}
        return {
            "total_ms": int((finished - started) * 1000),
            "posting_ms": int((last["posted"] - started) * 1000),
            "dice_ms": int((finished - last["posted"]) * 1000),
            "k": stamp["k"],
            "dice_round": stamp["dice_round"],
            "mode": stamp["mode"],
        }

    def act(self, body: dict) -> dict:
        def pick(b):
            actions = legal_actions(self.session.config, self.session.state)
            i = b.get("i")
            if type(i) is not int or not 0 <= i < len(actions):
                raise ApiError(400, "pick an action from the list")
            return actions[i]

        return self._play(body, pick)

    def set_party(self, body: dict) -> dict:
        out = self._play(body, lambda b: SetParty(_int_list(b.get("ids"), "ids")))
        out["notes"] = ["Party set."]
        return out

    def prepare(self, body: dict) -> dict:
        def build(b):
            cid = b.get("creature")
            if type(cid) is not int:
                raise ApiError(400, "creature must be an integer")
            return PrepareMoves(cid, _int_list(b.get("moves"), "moves"))

        out = self._play(body, build)
        out["notes"] = ["Moves prepared."]
        return out

    def delete_files(self) -> list[str]:
        """Delete every file this account has on the server (call with the lock held)."""
        self.closed = True
        gone = []
        for f in account.files(self.session.path):
            f.unlink()
            gone.append(f.name)
        return gone

    def handle(self, method: str, path: str, body: dict | None, query: dict | None = None) -> tuple[int, dict]:
        if self.closed:
            return 410, {"ok": False, "error": "This account was deleted.", "login": True}
        routes = {
            ("GET", "/api/view"): lambda: self.view(),
            ("GET", "/api/log"): lambda: self.save_log(query or {}),
            ("GET", "/api/account"): lambda: self.account(),
            ("GET", "/api/turnaround"): lambda: self.turnaround(query or {}),
            ("POST", "/api/act"): lambda: self.act(body),
            ("POST", "/api/party"): lambda: self.set_party(body),
            ("POST", "/api/prepare"): lambda: self.prepare(body),
            ("POST", "/api/verify"): lambda: self.verify(),
            ("GET", "/api/profile"): lambda: {"ok": True, **self.profile, "parts": dict(profile.FIELDS)},
            ("POST", "/api/profile"): lambda: self.set_profile(body),
        }
        route = routes.get((method, path))
        if route is None:
            return 404, {"ok": False, "error": "no such endpoint"}
        if method == "POST" and type(body) is not dict:
            return 400, {"ok": False, "error": "send a JSON object"}
        with self.lock:
            try:
                return 200, route()
            except ApiError as e:
                return e.status, {"ok": False, "error": str(e), "view": self.view()}


def _static_file(root: Path, rel: str) -> Path | None:
    path = (root / rel).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        return None
    return path


def _authorized(header: str | None, password: str) -> bool:
    """Whether a basic-auth header carries the password (any user name)."""
    kind, _, encoded = (header or "").partition(" ")
    if kind.lower() != "basic":
        return False
    try:
        given = base64.b64decode(encoded, validate=True).decode().partition(":")[2]
    except ValueError:
        return False
    return hmac.compare_digest(given.encode(), password.encode())


def session_token(password: str) -> str:
    """The session cookie's value: it changes whenever the password does."""
    return hmac.new(password.encode(), b"creature_dive session v1", "sha256").hexdigest()


def _local_path(target: str) -> str:
    """A same-site path to return to after signing in; anything else goes home."""
    if not target.startswith("/") or target.startswith("//") or "\\" in target:
        return "/"
    return target


def _html_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


class Games:
    """Every account's game, opened on first use. A single-player server is
    a Games with one account and no sign-in."""

    def __init__(self, opener, default: str | None = None, costs=None, store=None,
                 daily_limit: int | None = None, exempt: tuple = (), chat_hub: "chat.Hub | None" = None):
        self.opener = opener  # account id -> App
        self.chat = chat_hub if chat_hub is not None else chat.Hub(owners=exempt)
        self.default = default
        self.costs = costs
        self.store = store
        self.daily_limit = daily_limit
        self.exempt = set(exempt)
        self.apps: dict[str, App] = {}
        self.lock = threading.Lock()
        self.providers: list[dict] = []  # sign-ins offered, for linking from the account page

    @classmethod
    def single(cls, app: App, account_id: str = "player") -> "Games":
        """One player, who is also the owner in chat."""
        hub = chat.Hub(names={account_id: app.profile["name"]}, owners=(account_id,))
        return cls(lambda _id: app, default=account_id, costs=app.costs, chat_hub=hub)

    def get(self, account_id: str) -> App:
        with self.lock:
            app = self.apps.get(account_id)
            if app is None:
                app = self.opener(account_id)
                if account_id not in self.exempt and self.store is not None:
                    app.daily_limit = self.daily_limit
                app.on_move = lambda room, a=account_id: self.chat.moved(a, room)
                app.deletable = self.store is not None and account_id not in self.exempt
                if self.store is not None:  # stars on accounts deleted while this one was closed
                    with app.lock:
                        app.prune_friends(lambda f: self.store.get(f) is not None)
                self.apps[account_id] = app
        if self.store is not None:
            acct = self.store.get(account_id) or {}
            app.identity = {"identities": list(acct.get("identities", {}).values()), "created": acct.get("created"),
                            "providers": self.providers}
        return app

    def delete(self, account_id: str) -> list[str]:
        """Delete an account: its sign-in links first (so no new request gets
        in), then its files, chat name and open game. The owner's account
        can't be deleted this way. Returns the names of the deleted files."""
        if self.store is None:
            raise ApiError(400, "This server has no accounts: it's one local game.")
        if account_id in self.exempt:
            raise ApiError(400, "The owner's account can't be deleted from here.")
        try:
            self.store.remove(account_id)
        except ValueError:
            raise ApiError(404, "That account is already gone.") from None
        with self.lock:
            app = self.apps.pop(account_id, None)
        if app is None:
            app = self.opener(account_id)
        with app.lock:
            gone = app.delete_files()
        self.chat.forget(account_id)
        with self.lock:
            others = list(self.apps.values())
        for other in others:  # nobody keeps a star on it (closed accounts drop it when next opened)
            with other.lock:
                other.prune_friends(lambda f: f != account_id)
        return gone

    def cost_report(self) -> dict:
        if self.costs is None:
            return {"ok": True, "enabled": False}
        out = {"ok": True, "enabled": True, **self.costs()}
        if self.store is not None:
            out["accounts"] = self.store.count()
        return out


class OAuthSignIn:
    """Sign-in through one or more providers (web.oauth), for a multi-account
    server. Each provider gets /auth/<name> and /auth/<name>/callback."""

    def __init__(self, providers, store, secret: bytes, public_url: str | None = None):
        providers = providers if isinstance(providers, (list, tuple)) else [providers]
        self.providers = {p.name: p for p in providers}
        self.store = store
        self.secret = secret
        self.public_url = public_url.rstrip("/") if public_url else None

    def redirect_uri(self, headers, name: str) -> str:
        base = self.public_url
        if base is None:  # local: trust the browser's own address
            proto = headers.get("X-Forwarded-Proto") or "http"
            base = f"{proto}://{headers.get('Host')}"
        return f"{base}/auth/{name}/callback"

    def route(self, path: str) -> tuple:
        """(provider, is_callback) for /auth/<name>[/callback], else (None, False)."""
        parts = path.split("/")
        if len(parts) in (3, 4) and parts[1] == "auth" and parts[2] in self.providers:
            if len(parts) == 3:
                return self.providers[parts[2]], False
            if parts[3] == "callback":
                return self.providers[parts[2]], True
        return None, False


OAUTH_COOKIE = "cd_oauth"
OAUTH_PAGE = LOGIN_PAGE.split("<body>")[0] + """<body><div class="signin">
  <h1>Creature Dive</h1>
  <p style="margin:0;color:#a29fcc">Sign in to play. A new account is made the first time you sign in.</p>
  {error}
  {buttons}
  <p class="links"><a href="/about">About</a> · <a href="/privacy">Privacy</a> · <a href="/terms">Terms</a></p>
</div></body></html>
"""
OAUTH_BUTTON = """<form method="get" action="/auth/{provider}"><input type="hidden" name="next" value="{next}">
  <button type="submit">Sign in with {label}</button></form>"""


# Pages anyone can read, signed in or not: what the game is, its privacy
# policy and terms (with the server's contact address filled in).
PUBLIC_PAGES = {"/about": "about.html", "/privacy": "privacy.html", "/terms": "terms.html"}


def contact_html(contact: str | None) -> str:
    if not contact:
        return "the owner (this server has no contact address set yet)"
    return f'<a href="mailto:{_html_escape(contact)}">{_html_escape(contact)}</a>'


def make_handler(games: Games, quiet: bool = True, password: str | None = None, oauth: OAuthSignIn | None = None,
                 contact: str | None = None):
    token = session_token(password) if password is not None else None

    class Handler(BaseHTTPRequestHandler):
        server_version = "creature_dive"

        def _cookie(self, name: str) -> str:
            try:
                jar = SimpleCookie(self.headers.get("Cookie") or "")
            except CookieError:
                return ""
            return jar[name].value if name in jar else ""

        def _account(self) -> str | None:
            """The signed-in account's id, or None."""
            if oauth is not None:
                account_id = unsign(oauth.secret, self._cookie(COOKIE))
                return account_id if account_id and oauth.store.get(account_id) else None
            if password is None or _authorized(self.headers.get("Authorization"), password):
                return games.default
            return games.default if hmac.compare_digest(self._cookie(COOKIE).encode(), token.encode()) else None

        def _gate(self, path: str) -> App | None:
            """The signed-in account's game; otherwise None, and the request has been answered."""
            account_id = self._account()
            if account_id is not None:
                return games.get(account_id)
            if path.startswith("/api/"):
                self._json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "Sign in first.", "login": True})
            elif self.command == "GET" and (path == "/" or path.endswith(".html")):
                self._redirect("/login?next=" + quote(self.path, safe="/"))
            else:
                self._send(HTTPStatus.UNAUTHORIZED, b"sign in first", "text/plain")
            return None

        def _secure(self) -> str:
            return "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""

        def _redirect(self, to: str, *cookies: str) -> None:
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", to)
            for cookie in cookies:
                self.send_header("Set-Cookie", cookie)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _login_page(self, target: str, error: str = "", status: int = 200) -> None:
            bad = f'<p class="bad">{_html_escape(error)}</p>' if error else ""
            if oauth is not None:
                nxt = _html_escape(_local_path(target))
                buttons = "\n  ".join(OAUTH_BUTTON.replace("{provider}", p.name).replace("{label}", p.label).replace("{next}", nxt)
                                      for p in oauth.providers.values())
                page = OAUTH_PAGE.replace("{buttons}", buttons).replace("{error}", bad)
            else:
                page = LOGIN_PAGE.replace("{next}", _html_escape(_local_path(target))).replace("{error}", bad)
            self._send(status, page.encode(), "text/html; charset=utf-8")

        def _session_cookie(self, value: str) -> str:
            return f"{COOKIE}={value}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Lax{self._secure()}"

        def _login(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            form = {k: v[-1] for k, v in parse_qs(self.rfile.read(min(length, 4096)).decode(errors="replace")).items()}
            target = _local_path(form.get("next", "/"))
            if password is None:
                self._redirect(target)
                return
            if not hmac.compare_digest(form.get("password", "").encode(), password.encode()):
                time.sleep(1)  # slows guessing
                print(f"sign-in refused from {self.headers.get('Fly-Client-IP') or self.client_address[0]}", file=sys.stderr)
                self._login_page(target, "That's not the password.", HTTPStatus.UNAUTHORIZED)
                return
            self._redirect(target, self._session_cookie(token))

        def _oauth_start(self, provider, qs: str) -> None:
            """Send the browser to the provider. With ?link=1 and a signed-in
            account, the sign-in that comes back is added to that account."""
            q = parse_qs(qs)
            target = _local_path(q.get("next", ["/"])[-1])
            linking = self._account() if q.get("link", [""])[-1] == "1" else None
            state = secrets.token_urlsafe(24)
            signed = sign(oauth.secret, f"{state}|{quote(target, safe='')}|{linking or ''}", "oauth")
            cookie = f"{OAUTH_COOKIE}={signed}; Path=/auth; Max-Age=600; HttpOnly; SameSite=Lax{self._secure()}"
            self._redirect(provider.authorize_url(oauth.redirect_uri(self.headers, provider.name), state), cookie)

        def _oauth_finish(self, provider, qs: str) -> None:
            q = {k: v[-1] for k, v in parse_qs(qs).items()}
            kept = unsign(oauth.secret, self._cookie(OAUTH_COOKIE), "oauth") or ""
            state, _, rest = kept.partition("|")
            target, _, linking = rest.partition("|")
            target = _local_path(unquote(target)) if target else "/"
            if not state or not hmac.compare_digest(q.get("state", "").encode(), state.encode()):
                self._login_page(target, "That sign-in link expired. Try again.", HTTPStatus.BAD_REQUEST)
                return
            if "code" not in q:
                self._login_page(target, "Sign-in was cancelled.", HTTPStatus.BAD_REQUEST)
                return
            try:
                access = provider.exchange(q["code"], oauth.redirect_uri(self.headers, provider.name))
                who = provider.profile(access)
            except Exception as e:  # the provider said no, or couldn't be reached
                print(f"sign-in with {provider.name} failed: {e}", file=sys.stderr)
                self._login_page(target, f"{provider.label} sign-in didn't work. Try again.", HTTPStatus.BAD_GATEWAY)
                return
            clear = f"{OAUTH_COOKIE}=; Path=/auth; Max-Age=0; HttpOnly; SameSite=Lax{self._secure()}"
            if linking:
                # Only the account that asked, still signed in, can take the new sign-in.
                if self._account() != linking:
                    self._redirect("/account.html?link_error=signed-out", clear)
                    return
                try:
                    oauth.store.link(linking, provider.name, who["id"], who["login"], who["name"])
                except ValueError:
                    self._redirect("/account.html?link_error=taken", clear)
                    return
                self._redirect(f"/account.html?linked={provider.name}", clear)
                return
            acct = oauth.store.sign_in(provider.name, who["id"], who["login"], who["name"])
            self._redirect(target, self._session_cookie(sign(oauth.secret, acct["id"])), clear)

        def log_message(self, fmt, *args):
            if not quiet:
                super().log_message(fmt, *args)

        def _send(self, status: int, data: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _json(self, status: int, obj: dict) -> None:
            self._send(status, json.dumps(obj).encode(), "application/json")

        def do_GET(self):
            path, _, qs = self.path.partition("?")
            if path == "/healthz":
                self._send(200, b"ok", "text/plain")
                return
            if path == "/login":
                self._login_page(parse_qs(qs).get("next", ["/"])[-1])
                return
            provider, callback = oauth.route(path) if oauth is not None else (None, False)
            if provider is not None:
                (self._oauth_finish if callback else self._oauth_start)(provider, qs)
                return
            if path in PUBLIC_PAGES:
                page = (STATIC / PUBLIC_PAGES[path]).read_text().replace("{contact}", contact_html(contact))
                self._send(200, page.encode(), "text/html; charset=utf-8")
                return
            if path == "/costs":  # the cost record is public, like a hosting bill
                self._send(200, (STATIC / "costs.html").read_bytes(), "text/html; charset=utf-8")
                return
            if path == "/api/costs":
                try:
                    self._json(200, games.cost_report())
                except Exception as e:  # a bad record line mustn't take the page down
                    self._json(500, {"ok": False, "error": str(e)})
                return
            app = self._gate(path)
            if app is None:
                return
            if path == "/api/account/file":
                query = {k: v[-1] for k, v in parse_qs(qs).items()}
                with app.lock:
                    found = account.raw_file(app.session, query.get("name", ""))
                if found is None:
                    self._json(404, {"ok": False, "error": "not one of this account's files"})
                    return
                data, kind = found
                self.send_response(200)
                self.send_header("Content-Type", kind + "; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                if query.get("download"):
                    self.send_header("Content-Disposition", f'attachment; filename="{query["name"]}"')
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/chat":
                self._chat_poll(app, {k: v[-1] for k, v in parse_qs(qs).items()})
                return
            if path.startswith("/api/"):
                query = {k: v[-1] for k, v in parse_qs(qs).items()}
                self._json(*app.handle("GET", path, None, query))
                return
            if path == "/":
                path = "/index.html"
            root, rel = (ASSETS, path[len("/assets/"):]) if path.startswith("/assets/") else (STATIC, path[1:])
            f = _static_file(root, rel)
            if f is None:
                self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
                return
            kind = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            self._send(200, f.read_bytes(), kind)

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if path == "/login":
                self._login()
                return
            if path == "/logout":
                self._redirect("/login", f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax{self._secure()}")
                return
            app = self._gate(path)
            if app is None:
                return
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length) or b"null")
            except ValueError:
                self._json(400, {"ok": False, "error": "bad JSON"})
                return
            if path == "/api/chat":
                self._chat_say(app, body)
                return
            if path == "/api/account/delete":
                self._delete_account(body)
                return
            if path == "/api/chat/friend":
                self._chat_friend(app, body)
                return
            if path == "/api/chat/leave":
                games.chat.leave(self._account())
                self._json(200, {"ok": True})
                return
            self._json(*app.handle("POST", path, body))

        def _delete_account(self, body) -> None:
            if type(body) is not dict or body != {"confirm": "delete"}:
                self._json(400, {"ok": False, "error": 'send {"confirm": "delete"}'})
                return
            try:
                gone = games.delete(self._account())
            except ApiError as e:
                self._json(e.status, {"ok": False, "error": str(e)})
                return
            data = json.dumps({"ok": True, "deleted": gone}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Set-Cookie", f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax{self._secure()}")
            self.end_headers()
            self.wfile.write(data)

        # Chat runs outside the game's lock: a poll can wait for a while, and
        # the game must stay playable meanwhile.
        def _chat_poll(self, app: App, query: dict) -> None:
            try:
                since = int(query.get("since", "0"))
                wait = int(query.get("wait", str(chat.WAIT_SECONDS)))
            except ValueError:
                self._json(400, {"ok": False, "error": "since and wait are whole numbers"})
                return
            if since < 0 or not 0 <= wait <= chat.WAIT_SECONDS:
                self._json(400, {"ok": False, "error": f"since is 0 or more; wait is 0 to {chat.WAIT_SECONDS}"})
                return
            with app.lock:
                room = app.chat_room()
            if query.get("room") != room:
                since = 0  # the page thought it was elsewhere: send this room's lines from the start
            # The profile is replaced whole on each change, so reading it needs no lock.
            out = games.chat.poll(self._account(), room, since, wait, friends=lambda: frozenset(app.profile["friends"]))
            with app.lock:
                out["room_name"] = app.room_name(out["room"])
            self._json(200, {"ok": True, **out})

        def _chat_friend(self, app: App, body) -> None:
            if type(body) is not dict or set(body) != {"name", "on"} or type(body["on"]) is not bool:
                self._json(400, {"ok": False, "error": 'send {"name": ..., "on": true or false}'})
                return
            account_id = self._account()
            try:
                target = games.chat.lookup(body["name"])
            except chat.ChatError as e:
                self._json(400, {"ok": False, "error": str(e)})
                return
            if target == account_id:
                self._json(400, {"ok": False, "error": "That's you."})
                return
            try:
                with app.lock:
                    friends = app.set_friend(target, body["on"])
            except ApiError as e:
                self._json(e.status, {"ok": False, "error": str(e)})
                return
            names = sorted((n for n in map(games.chat.name, friends) if n is not None), key=str.lower)
            self._json(200, {"ok": True, "friends": names})

        def _chat_say(self, app: App, body) -> None:
            account_id = self._account()
            if type(body) is not dict or set(body) != {"text"}:
                self._json(400, {"ok": False, "error": 'send {"text": ...}'})
                return
            try:
                text = chat.check_text(body["text"])
                cmd, _, rest = text.partition(" ")
                if cmd == "/nick":
                    old = games.chat.name(account_id)
                    name = games.chat.claim(account_id, rest.strip())
                    try:
                        with app.lock:
                            app.set_name(name)
                    except Exception:
                        games.chat.release(account_id, old)
                        raise
                    self._json(200, {"ok": True, "name": name})
                    return
                with app.lock:
                    room = app.chat_room()
                self._json(200, {"ok": True, "line": games.chat.say(account_id, room, text)})
            except chat.ChatError as e:
                self._json(400, {"ok": False, "error": str(e)})

    return Handler


def serve(app: "App | Games", host: str, port: int, quiet: bool = True, password: str | None = None,
          oauth: OAuthSignIn | None = None, contact: str | None = None) -> ThreadingHTTPServer:
    if password is not None and not password:
        raise ValueError("the password is empty")
    games = app if isinstance(app, Games) else Games.single(app)
    if oauth is not None:
        games.providers = [{"name": p.name, "label": p.label} for p in oauth.providers.values()]
    return ThreadingHTTPServer((host, port), make_handler(games, quiet, password, oauth, contact))
