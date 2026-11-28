"""Many accounts on one server: signed cookies, the account list, GitHub and
Google sign-in (with stand-ins for both), linking a second sign-in, one save
per account, and the daily timestamp limit."""

import http.client
import json
import os
import threading
import urllib.parse
from pathlib import Path

import pytest

from cli.render import Labels
from cli.savefile import Session
from web.accounts import AccountStore, load_secret, sign, unsign
from web.oauth import GitHub, Google, OAuthError
from web.server import COOKIE, OAUTH_COOKIE, App, Games, OAuthSignIn, serve

from .test_ledger import T0, _play, public_dice

ROOT = Path(__file__).resolve().parent.parent
LABELS = Labels.load(ROOT / "labels" / "prototype-labels.json")
SECRET = b"k" * 32


# --------------------------------------------------------------------------- pieces


def test_signed_values_round_trip_and_refuse_tampering():
    s = sign(SECRET, "a-123")
    assert unsign(SECRET, s) == "a-123"
    assert unsign(b"other", s) is None
    assert unsign(SECRET, "a-124" + s[5:]) is None
    assert unsign(SECRET, s, purpose="oauth") is None  # a sign-in state can't pass as a session
    assert unsign(SECRET, "") is None and unsign(SECRET, "no-dot") is None


def test_the_session_secret_is_made_once_and_kept(tmp_path, monkeypatch):
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    path = tmp_path / "d" / "session-secret"
    first = load_secret(path)
    assert len(first) == 64 and load_secret(path) == first
    assert oct(os.stat(path).st_mode & 0o777) == "0o600"
    monkeypatch.setenv("SESSION_SECRET", "from-env")
    assert load_secret(path) == b"from-env"


def test_accounts_link_by_provider_id_and_honour_claims(tmp_path):
    path = tmp_path / "accounts.json"
    store = AccountStore(path, claims={"github:1": "player"}, clock=lambda: T0)
    owner = store.sign_in("github", "1", "owner", "The Owner")
    assert owner["id"] == "player" and owner["created"] == T0
    alice = store.sign_in("github", "2", "alice", None)
    assert alice["id"].startswith("a-") and alice["id"] != "player"
    # A renamed GitHub account keeps its account; the new user name is kept.
    again = AccountStore(path, clock=lambda: T0 + 5).sign_in("github", "2", "alice-renamed", "Alice")
    assert again["id"] == alice["id"] and again["identities"]["github:2"]["login"] == "alice-renamed"
    assert AccountStore(path).count() == 2
    stored = json.loads(path.read_text())
    assert "email" not in json.dumps(stored) and stored["links"] == {"github:1": "player", "github:2": alice["id"]}


def test_github_sign_in_steps():
    calls = []

    def fetch(req):
        calls.append(req)
        if req.full_url.endswith("/access_token"):
            body = urllib.parse.parse_qs(req.data.decode())
            return {"access_token": "t1"} if body["code"] == ["good"] else {"error": "bad_verification_code"}
        assert req.get_header("Authorization") == "Bearer t1"
        return {"id": 42, "login": "octo", "name": None}

    gh = GitHub("cid", "csecret", fetch)
    url = urllib.parse.urlparse(gh.authorize_url("https://x.example/auth/github/callback", "st8"))
    q = urllib.parse.parse_qs(url.query)
    assert url.netloc == "github.com" and q["client_id"] == ["cid"] and q["state"] == ["st8"] and "scope" not in q
    assert gh.profile(gh.exchange("good", "r")) == {"id": "42", "login": "octo", "name": None}
    with pytest.raises(OAuthError, match="bad_verification_code"):
        gh.exchange("bad", "r")
    with pytest.raises(OAuthError):
        GitHub("", "", fetch)


def test_google_sign_in_steps():
    def fetch(req):
        if req.full_url == "https://oauth2.googleapis.com/token":
            body = urllib.parse.parse_qs(req.data.decode())
            assert body["grant_type"] == ["authorization_code"] and body["client_secret"] == ["gsecret"]
            return {"access_token": "g1", "id_token": "unused"} if body["code"] == ["good"] else {"error": "invalid_grant"}
        assert req.full_url == "https://openidconnect.googleapis.com/v1/userinfo"
        assert req.get_header("Authorization") == "Bearer g1"
        return {"sub": "1098", "name": "Ada Lovelace", "given_name": "Ada"}

    g = Google("gid", "gsecret", fetch)
    url = urllib.parse.urlparse(g.authorize_url("https://x.example/auth/google/callback", "st8"))
    q = urllib.parse.parse_qs(url.query)
    assert url.netloc == "accounts.google.com" and q["client_id"] == ["gid"] and q["state"] == ["st8"]
    assert q["scope"] == ["openid profile"] and q["response_type"] == ["code"]  # no email asked for
    assert g.profile(g.exchange("good", "r")) == {"id": "1098", "login": "Ada", "name": "Ada Lovelace"}
    with pytest.raises(OAuthError, match="invalid_grant"):
        g.exchange("bad", "r")
    with pytest.raises(OAuthError, match="who you are"):
        Google("gid", "gsecret", lambda req: {"access_token": "g1"} if "token" in req.full_url else {}).profile("g1")
    with pytest.raises(OAuthError):
        Google("", "x", fetch)


def test_a_second_sign_in_links_to_an_account_but_never_steals_one(tmp_path):
    store = AccountStore(tmp_path / "accounts.json", claims={"github:1": "player"})
    store.sign_in("github", "1", "owner", None)
    linked = store.link("player", "google", "g1", "Owner", "The Owner")
    assert set(linked["identities"]) == {"github:1", "google:g1"}
    assert store.sign_in("google", "g1", "Owner", None)["id"] == "player"  # either sign-in opens it
    bob = store.sign_in("google", "g2", "Bob", None)
    with pytest.raises(ValueError, match="its own account"):
        store.link("player", "google", "g2", "Bob", None)
    with pytest.raises(ValueError, match="its own account"):
        store.link(bob["id"], "github", "1", "owner", None)  # a claimed sign-in is spoken for too
    with pytest.raises(ValueError):
        store.link("a-nobody", "google", "g3", "X", None)
    assert store.count() == 2


# --------------------------------------------------------------------------- the server


class FakeGoogle:
    """Stands in for Google, the same way."""

    name, label = "google", "Google"

    def authorize_url(self, redirect_uri, state):
        return "https://google.example/auth?" + urllib.parse.urlencode({"redirect_uri": redirect_uri, "state": state})

    def exchange(self, code, redirect_uri):
        if not code.startswith("code-"):
            raise OAuthError("bad code")
        return code

    def profile(self, token):
        _, pid, login = token.split("-", 2)
        return {"id": pid, "login": login, "name": login.title()}


class FakeGitHub:
    """Stands in for GitHub: the code says who signs in ("code-<id>-<login>")."""

    name, label = "github", "GitHub"

    def authorize_url(self, redirect_uri, state):
        return "https://github.example/authorize?" + urllib.parse.urlencode({"redirect_uri": redirect_uri, "state": state})

    def exchange(self, code, redirect_uri):
        if not code.startswith("code-"):
            raise OAuthError("bad code")
        return code

    def profile(self, token):
        _, pid, login = token.split("-", 2)
        return {"id": pid, "login": login, "name": None}


@pytest.fixture
def server(config, tmp_path):
    store = AccountStore(tmp_path / "accounts.json", claims={"github:1": "player"})

    def opener(account_id):
        return App(Session.new(config, tmp_path / f"{account_id}.json", account_id), LABELS)

    games = Games(opener, store=store, daily_limit=5, exempt=("player",))
    srv = serve(games, "127.0.0.1", 0, oauth=OAuthSignIn([FakeGitHub(), FakeGoogle()], store, SECRET))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv, games, store
    srv.shutdown()
    srv.server_close()


def _client(srv):
    port = srv.server_address[1]

    def req(method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, r.headers, data

    def cookies(headers):
        return {c.split("=", 1)[0]: c.split("=", 1)[1].split(";")[0] for c in headers.get_all("Set-Cookie") or []}

    def round_trip(provider, pid, login, start, jar=None):
        status, h, _ = req("GET", start, jar)
        assert status == 303
        to = urllib.parse.urlparse(h["Location"])
        q = urllib.parse.parse_qs(to.query)
        assert to.netloc == f"{provider}.example"
        assert q["redirect_uri"] == [f"http://127.0.0.1:{port}/auth/{provider}/callback"]
        oauth_cookie = cookies(h)[OAUTH_COOKIE]
        back = f"/auth/{provider}/callback?state={q['state'][0]}&code=code-{pid}-{login}"
        both = f"{OAUTH_COOKIE}={oauth_cookie}" + (f"; {jar['Cookie']}" if jar else "")
        return req("GET", back, {"Cookie": both})

    def sign_in(pid, login, next_="/account.html", provider="github"):
        status, h, _ = round_trip(provider, pid, login, f"/auth/{provider}?next=" + urllib.parse.quote(next_))
        assert status == 303 and h["Location"] == next_
        return {"Cookie": f"{COOKIE}={cookies(h)[COOKIE]}"}

    def link(jar, provider, pid, login):
        status, h, _ = round_trip(provider, pid, login, f"/auth/{provider}?link=1&next=/account.html", jar)
        assert status == 303 and COOKIE not in cookies(h)  # linking keeps the session as it is
        return h["Location"]

    req.round_trip = round_trip
    req.link = link
    return req, sign_in, cookies


def test_signed_out_visitors_are_sent_to_sign_in(server):
    srv, _, _ = server
    req, _, _ = _client(srv)
    status, h, _ = req("GET", "/handheld.html")
    assert status == 303 and h["Location"] == "/login?next=/handheld.html"
    status, _, page = req("GET", "/login?next=/handheld.html")
    assert status == 200 and b"Sign in with GitHub" in page and b'action="/auth/github"' in page
    assert b"Sign in with Google" in page and b'action="/auth/google"' in page
    assert b'name="password"' not in page
    assert req("GET", "/api/view")[0] == 401
    assert req("GET", "/costs")[0] == 200 and req("GET", "/healthz")[0] == 200
    # A forged or unknown account cookie is no better than none.
    assert req("GET", "/api/view", {"Cookie": f"{COOKIE}=player.0000"})[0] == 401
    assert req("GET", "/api/view", {"Cookie": f"{COOKIE}={sign(SECRET, 'a-nobody')}"})[0] == 401


def test_each_sign_in_gets_its_own_game(server, tmp_path):
    srv, games, store = server
    req, sign_in, _ = _client(srv)
    owner = sign_in("1", "owner")
    alice = sign_in("2", "alice", "/handheld.html")
    # The owner's claim maps to the existing "player" save; Alice gets a fresh account.
    a = json.loads(req("GET", "/api/account", owner)[2])
    assert a["account"] == "player" and a["identity"]["identities"][0]["login"] == "owner"
    assert a["daily_limit"] is None
    b = json.loads(req("GET", "/api/account", alice)[2])
    assert b["account"].startswith("a-") and b["seed"] != a["seed"] and b["daily_limit"] == 5
    # Playing as Alice doesn't touch the owner's game.
    status, _, data = req("POST", "/api/act", {**alice, "Content-Type": "application/json"},
                          json.dumps({"log_len": 0, "i": 0}))
    assert status == 200 and json.loads(data)["view"]["log_len"] == 1
    assert json.loads(req("GET", "/api/view", owner)[2])["log_len"] == 0
    assert (tmp_path / f"{b['account']}.json").exists()
    # Signing in again finds the same account.
    assert json.loads(req("GET", "/api/account", sign_in("2", "alice"))[2])["account"] == b["account"]
    assert store.count() == 2


def test_google_sign_in_and_linking_from_the_account_page(server):
    srv, games, store = server
    req, sign_in, _ = _client(srv)
    owner = sign_in("1", "owner")
    a = json.loads(req("GET", "/api/account", owner)[2])
    assert [p["name"] for p in a["identity"]["providers"]] == ["github", "google"]
    # Link Google to the owner's account: the session stays, and Google now opens the same account.
    assert req.link(owner, "google", "g1", "owner") == "/account.html?linked=google"
    via_google = sign_in("g1", "owner", provider="google")
    assert json.loads(req("GET", "/api/account", via_google)[2])["account"] == "player"
    providers = {i["provider"] for i in json.loads(req("GET", "/api/account", owner)[2])["identity"]["identities"]}
    assert providers == {"github", "google"}
    # A Google sign-in that already has its own account isn't moved.
    carol = sign_in("g2", "carol", provider="google")
    carol_id = json.loads(req("GET", "/api/account", carol)[2])["account"]
    assert carol_id.startswith("a-")
    assert req.link(owner, "google", "g2", "carol") == "/account.html?link_error=taken"
    assert json.loads(req("GET", "/api/account", carol)[2])["account"] == carol_id
    # Linking needs you to be signed in, as the account that asked, when it comes back.
    status, h, _ = req.round_trip("google", "g3", "dan", "/auth/google?link=1&next=/account.html", owner)
    assert status == 303
    status, h, _ = req.round_trip("google", "g4", "erin", "/auth/google?link=1&next=/account.html")
    assert status == 303 and h["Location"] == "/account.html"  # not signed in: an ordinary sign-in
    assert store.count() == 3  # owner, carol, erin; dan was linked to the owner
    # Started as the owner but finished signed in as someone else: nothing is linked.
    status, h, _ = req("GET", "/auth/google?link=1&next=/account.html", owner)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h["Location"]).query)
    started = h.get_all("Set-Cookie")[0].split(";")[0]
    status, h, _ = req("GET", f"/auth/google/callback?state={q['state'][0]}&code=code-g5-fay", {"Cookie": f"{started}; {carol['Cookie']}"})
    assert status == 303 and h["Location"] == "/account.html?link_error=signed-out"
    assert store.count() == 3 and "google:g5" not in json.dumps(store.data)


def test_players_can_delete_their_account_and_everything_in_it(server, tmp_path):
    srv, games, store = server
    req, sign_in, cookies = _client(srv)
    owner = sign_in("1", "owner")
    alice = sign_in("2", "alice")
    json_headers = {**alice, "Content-Type": "application/json"}
    a = json.loads(req("GET", "/api/account", alice)[2])
    me = a["account"]
    assert a["deletable"] is True and json.loads(req("GET", "/api/account", owner)[2])["deletable"] is False
    req("POST", "/api/act", json_headers, json.dumps({"log_len": 0, "i": 0}))
    req("POST", "/api/chat", json_headers, json.dumps({"text": "/nick Alice"}))
    assert sorted(f.name for f in tmp_path.glob(f"{me}*")) == [f"{me}.json", f"{me}.profile.json"]
    # It takes the word "delete", exactly.
    assert req("POST", "/api/account/delete", json_headers, json.dumps({"confirm": "yes"}))[0] == 400
    status, h, data = req("POST", "/api/account/delete", json_headers, json.dumps({"confirm": "delete"}))
    out = json.loads(data)
    assert status == 200 and sorted(out["deleted"]) == [f"{me}.json", f"{me}.profile.json"]
    assert cookies(h)[COOKIE] == ""  # signed out
    assert list(tmp_path.glob(f"{me}*")) == [] and store.get(me) is None
    assert "github:2" not in json.dumps(store.data)
    assert games.chat.name(me) is None  # the chat name is free again
    assert req("GET", "/api/view", alice)[0] == 401  # the old cookie opens nothing
    # Signing in again starts a new account; the name can be taken again.
    again = json.loads(req("GET", "/api/account", sign_in("2", "alice"))[2])["account"]
    assert again != me and again.startswith("a-")
    # The owner's account can't be deleted from the page.
    status, _, data = req("POST", "/api/account/delete", {**owner, "Content-Type": "application/json"}, json.dumps({"confirm": "delete"}))
    assert status == 400 and "owner" in json.loads(data)["error"] and store.get("player")


def test_the_public_pages_need_no_sign_in_and_show_the_contact(config, tmp_path):
    store = AccountStore(tmp_path / "accounts.json")
    games = Games(lambda a: App(Session.new(config, tmp_path / f"{a}.json", a), LABELS), store=store)
    for contact, want in [("game@example.org", b'href="mailto:game@example.org"'), (None, b"no contact address set")]:
        srv = serve(games, "127.0.0.1", 0, oauth=OAuthSignIn(FakeGitHub(), store, SECRET), contact=contact)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        req, _, _ = _client(srv)
        try:
            for path in ("/privacy", "/terms"):
                status, _, page = req("GET", path)
                assert status == 200 and want in page and b"{contact}" not in page
            status, _, page = req("GET", "/about")
            assert status == 200 and b'href="/privacy"' in page and b'href="/terms"' in page
            status, _, page = req("GET", "/login")
            assert b'href="/privacy"' in page and b'href="/terms"' in page
        finally:
            srv.shutdown()
            srv.server_close()


def test_the_sign_in_state_must_match(server):
    srv, _, _ = server
    req, _, cookies = _client(srv)
    status, h, _ = req("GET", "/auth/github?next=/")
    jar = {"Cookie": f"{OAUTH_COOKIE}={cookies(h)[OAUTH_COOKIE]}"}
    status, h, page = req("GET", "/auth/github/callback?state=wrong&code=code-2-x", jar)
    assert status == 400 and COOKIE not in cookies(h) and b"expired" in page
    state = urllib.parse.parse_qs(urllib.parse.urlparse(req("GET", "/auth/github")[1]["Location"]).query)["state"][0]
    assert req("GET", f"/auth/github/callback?state={state}&code=code-2-x")[0] == 400  # no state cookie
    status, h, page = req("GET", "/auth/github/callback?state=x&code=nope", jar)
    assert status == 400


def test_a_failed_exchange_and_sign_out(server):
    srv, _, _ = server
    req, sign_in, cookies = _client(srv)
    status, h, _ = req("GET", "/auth/github?next=/")
    state = urllib.parse.parse_qs(urllib.parse.urlparse(h["Location"]).query)["state"][0]
    jar = {"Cookie": f"{OAUTH_COOKIE}={cookies(h)[OAUTH_COOKIE]}"}
    status, h, page = req("GET", f"/auth/github/callback?state={state}&code=bad", jar)
    assert status == 502 and b"GitHub sign-in didn" in page
    me = sign_in("3", "bob")
    status, h, _ = req("POST", "/logout", me)
    assert status == 303 and h["Location"] == "/login" and cookies(h)[COOKIE] == ""


def test_the_daily_limit_counts_todays_timestamps(config, tmp_path):
    s = Session.new(config, tmp_path / "a-public.json", "alice", public_dice(tmp_path))
    app = App(s, LABELS)
    app.clock = lambda: T0 + 60  # the fake relay stamps everything at T0
    app.daily_limit = 3
    with pytest.raises(AssertionError):
        _play_via_api(app, 200)
    assert app.used_today() == 3
    status, out = _last
    assert status == 429 and "midnight UTC" in out["error"]
    app.clock = lambda: T0 + 86400  # the next day
    assert app.used_today() == 0
    assert app.handle("POST", "/api/act", {"log_len": app.view()["log_len"], "i": 0})[0] == 200


_last = None


def _play_via_api(app, n):
    """Take the first legal action n times through the API; stops (AssertionError) on a refusal."""
    global _last
    for _ in range(n):
        v = app.view()
        _last = app.handle("POST", "/api/act", {"log_len": v["log_len"], "i": 0})
        assert _last[0] == 200, _last
