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

log_len must match the save's log length, so a double press or a stale tab
can't play an action twice.

With a password set (python -m web --password-env NAME), every request but
GET /healthz, /costs, /api/costs and the sign-in page needs a session cookie
(from POST /login) or HTTP basic auth with that password (any user name). Pages without either are
sent to /login; API calls get 401 and the page goes there itself.
"""

import base64
import hmac
import json
import mimetypes
import sys
import threading
import time
from dataclasses import replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs, quote

from cli.render import Labels, describe_change
from cli.savefile import Session
from engine.actions import PrepareMoves, SetParty
from engine.errors import EngineError
from engine.legal import legal_actions

from engine.state import state_hash
from sim.turnaround import home_chance, trip_start, turnaround

from . import account, tools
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
  form { width: min(320px, calc(100vw - 32px)); display: grid; gap: 12px; }
  h1 { margin: 0 0 4px; font-size: 22px; }
  input, button { font: inherit; padding: 12px; border-radius: 10px; border: 1px solid #4a4680; }
  input { background: #221f40; color: inherit; }
  button { background: #e0457b; color: #fff; border: 0; font-weight: 600; }
  .bad { color: #ff8fa3; margin: 0; }
</style></head>
<body><form method="post" action="/login">
  <h1>Creature Dive</h1>
  <input type="hidden" name="next" value="{next}">
  <input type="password" name="password" placeholder="Password" autocomplete="current-password" autofocus required>
  {error}
  <button type="submit">Sign in</button>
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
        return out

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
        return account.account(self.labels, self.session, self.history, relay)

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
        try:
            s.play(action)
        except EngineError as e:
            raise ApiError(400, f"not allowed: {e}") from None
        except (RuntimeError, TimeoutError, OSError) as e:  # the relay or drand, with public dice
            raise ApiError(503, f"Couldn't get a timestamp for that, so nothing happened. Try again. ({e})") from None
        self.history.observe(before, s.state)
        notes = action_notes(s.config, self.labels, before, s.state, action)
        notes += describe_change(s.config, self.labels, before, s.state)
        outcome = battle_outcome(before, s.state)
        return {"ok": True, "notes": notes, "outcome": outcome, "view": self.view()}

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

    def handle(self, method: str, path: str, body: dict | None, query: dict | None = None) -> tuple[int, dict]:
        routes = {
            ("GET", "/api/view"): lambda: self.view(),
            ("GET", "/api/log"): lambda: self.save_log(query or {}),
            ("GET", "/api/account"): lambda: self.account(),
            ("GET", "/api/turnaround"): lambda: self.turnaround(query or {}),
            ("POST", "/api/act"): lambda: self.act(body),
            ("POST", "/api/party"): lambda: self.set_party(body),
            ("POST", "/api/prepare"): lambda: self.prepare(body),
            ("POST", "/api/verify"): lambda: self.verify(),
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


def make_handler(app: App, quiet: bool = True, password: str | None = None):
    token = session_token(password) if password is not None else None

    class Handler(BaseHTTPRequestHandler):
        server_version = "creature_dive"

        def _signed_in(self) -> bool:
            if password is None or _authorized(self.headers.get("Authorization"), password):
                return True
            try:
                jar = SimpleCookie(self.headers.get("Cookie") or "")
            except CookieError:
                return False
            given = jar[COOKIE].value if COOKIE in jar else ""
            return hmac.compare_digest(given.encode(), token.encode())

        def _gate(self, path: str) -> bool:
            """True when the request may go on; otherwise it has been answered."""
            if self._signed_in():
                return True
            if path.startswith("/api/"):
                self._json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "Sign in first.", "login": True})
            elif self.command == "GET" and (path == "/" or path.endswith(".html")):
                self._redirect("/login?next=" + quote(self.path, safe="/"))
            else:
                self._send(HTTPStatus.UNAUTHORIZED, b"sign in first", "text/plain")
            return False

        def _redirect(self, to: str, cookie: str | None = None) -> None:
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", to)
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _login_page(self, target: str, error: str = "", status: int = 200) -> None:
            bad = f'<p class="bad">{error}</p>' if error else ""
            page = LOGIN_PAGE.replace("{next}", _html_escape(_local_path(target))).replace("{error}", bad)
            self._send(status, page.encode(), "text/html; charset=utf-8")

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
            secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            cookie = f"{COOKIE}={token}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Lax{secure}"
            self._redirect(target, cookie)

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
            if path == "/costs":  # the cost record is public, like a hosting bill
                self._send(200, (STATIC / "costs.html").read_bytes(), "text/html; charset=utf-8")
                return
            if path == "/api/costs":
                try:
                    self._json(200, app.cost_report())
                except Exception as e:  # a bad record line mustn't take the page down
                    self._json(500, {"ok": False, "error": str(e)})
                return
            if not self._gate(path):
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
            if not self._gate(path):
                return
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length) or b"null")
            except ValueError:
                self._json(400, {"ok": False, "error": "bad JSON"})
                return
            self._json(*app.handle("POST", path, body))

    return Handler


def serve(app: App, host: str, port: int, quiet: bool = True, password: str | None = None) -> ThreadingHTTPServer:
    if password is not None and not password:
        raise ValueError("the password is empty")
    return ThreadingHTTPServer((host, port), make_handler(app, quiet, password))
