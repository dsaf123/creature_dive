"""Sign-in providers (OAuth 2): GitHub and Google. Each takes the same three
steps (Apple could be added the same way):

1. authorize_url: where to send the browser, with a one-time `state`.
2. exchange: trade the code it comes back with for an access token.
3. profile: read the user's id, user name and display name with it.

The access token is used once and thrown away, and no email is asked for.
GitHub needs no scopes for a user's public id and name. Google is asked for
`openid profile` only: its stable user id (`sub`) and display name. Google's
id is read from its userinfo endpoint with the token, over HTTPS, rather than
from the signed id token, which would need RSA (not in the standard library).
"""

import json
import os
import ssl
import urllib.error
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


class Google:
    name = "google"
    label = "Google"

    def __init__(self, client_id: str, client_secret: str, fetch=_json):
        if not client_id or not client_secret:
            raise OAuthError("Google sign-in needs a client id and secret")
        self.client_id = client_id
        self.client_secret = client_secret
        self.fetch = fetch

    def authorize_url(self, redirect_uri: str, state: str) -> str:
        q = urllib.parse.urlencode({"client_id": self.client_id, "redirect_uri": redirect_uri, "response_type": "code",
                                    "scope": "openid profile", "state": state, "prompt": "select_account"})
        return f"https://accounts.google.com/o/oauth2/v2/auth?{q}"

    def exchange(self, code: str, redirect_uri: str) -> str:
        body = urllib.parse.urlencode({"client_id": self.client_id, "client_secret": self.client_secret, "code": code,
                                       "redirect_uri": redirect_uri, "grant_type": "authorization_code"}).encode()
        req = urllib.request.Request("https://oauth2.googleapis.com/token", body, {
            "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded", "User-Agent": USER_AGENT})
        try:
            reply = self.fetch(req)
        except urllib.error.HTTPError as e:  # Google answers a bad code with 400 and a JSON reason
            try:
                reply = json.load(e)
            except ValueError:
                raise OAuthError(f"Google said {e.code}") from None
        if "access_token" not in reply:
            raise OAuthError(reply.get("error_description") or reply.get("error") or "no access token")
        return reply["access_token"]

    def profile(self, token: str) -> dict:
        req = urllib.request.Request("https://openidconnect.googleapis.com/v1/userinfo", headers={
            "Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": USER_AGENT})
        u = self.fetch(req)
        if not u.get("sub"):
            raise OAuthError("Google didn't say who you are")
        name = u.get("name") or None
        return {"id": str(u["sub"]), "login": u.get("given_name") or name or "Google user", "name": name}


PROVIDERS = {"github": (GitHub, "GITHUB"), "google": (Google, "GOOGLE")}


def from_env(name: str):
    """A provider, with its client id and secret from $<NAME>_CLIENT_ID and $<NAME>_CLIENT_SECRET."""
    if name not in PROVIDERS:
        raise OAuthError(f"unknown sign-in provider {name!r}")
    cls, env = PROVIDERS[name]
    return cls(os.environ.get(f"{env}_CLIENT_ID", ""), os.environ.get(f"{env}_CLIENT_SECRET", ""))
