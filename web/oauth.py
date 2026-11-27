"""Sign-in providers (OAuth 2). GitHub now; Google and Apple can be added as
more entries in PROVIDERS with the same three steps:

1. authorize_url: where to send the browser, with a one-time `state`.
2. exchange: trade the code it comes back with for an access token.
3. profile: read the user's id, user name and display name with it.

The access token is used once and thrown away. No scopes are asked for:
a GitHub user's public id and name need none.
"""

import json
import os
import ssl
import urllib.parse
import urllib.request

USER_AGENT = "creature-dive"
_ctx = None


def _context() -> ssl.SSLContext:
    global _ctx
    if _ctx is None:
        ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)
        if not ctx.get_ca_certs() and os.path.exists("/etc/ssl/cert.pem"):
            ctx.load_verify_locations("/etc/ssl/cert.pem")  # python.org builds on macOS ship without one
        _ctx = ctx
    return _ctx


def _json(req: urllib.request.Request) -> dict:
    with urllib.request.urlopen(req, timeout=15, context=_context()) as r:
        return json.load(r)


class OAuthError(Exception):
    pass


class GitHub:
    name = "github"
    label = "GitHub"

    def __init__(self, client_id: str, client_secret: str, fetch=_json):
        if not client_id or not client_secret:
            raise OAuthError("GitHub sign-in needs a client id and secret")
        self.client_id = client_id
        self.client_secret = client_secret
        self.fetch = fetch

    def authorize_url(self, redirect_uri: str, state: str) -> str:
        q = urllib.parse.urlencode({"client_id": self.client_id, "redirect_uri": redirect_uri, "state": state,
                                    "allow_signup": "true"})
        return f"https://github.com/login/oauth/authorize?{q}"

    def exchange(self, code: str, redirect_uri: str) -> str:
        body = urllib.parse.urlencode({"client_id": self.client_id, "client_secret": self.client_secret,
                                       "code": code, "redirect_uri": redirect_uri}).encode()
        req = urllib.request.Request("https://github.com/login/oauth/access_token", body,
                                     {"Accept": "application/json", "User-Agent": USER_AGENT})
        reply = self.fetch(req)
        if "access_token" not in reply:
            raise OAuthError(reply.get("error_description") or reply.get("error") or "no access token")
        return reply["access_token"]

    def profile(self, token: str) -> dict:
        req = urllib.request.Request("https://api.github.com/user", headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": USER_AGENT})
        u = self.fetch(req)
        if "id" not in u:
            raise OAuthError("GitHub didn't say who you are")
        return {"id": str(u["id"]), "login": u.get("login") or str(u["id"]), "name": u.get("name")}


def from_env(name: str):
    if name == "github":
        return GitHub(os.environ.get("GITHUB_CLIENT_ID", ""), os.environ.get("GITHUB_CLIENT_SECRET", ""))
    raise OAuthError(f"unknown sign-in provider {name!r}")
